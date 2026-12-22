"""
Tests for oracle_bridge.resilience — retry logic, degraded mode, DLQ.
"""

from __future__ import annotations

import json
import os
import random
import sqlite3
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

import pytest

from oracle_bridge.resilience import (
    DeadLetterQueue,
    DegradedModeState,
    RetryConfig,
    compute_backoff,
    retry,
)


# ── Retry Logic ───────────────────────────────────────────────────────────────


class TestComputeBackoff:
    def test_increases_with_attempt(self) -> None:
        config = RetryConfig(base_delay_seconds=1.0, jitter_factor=0.0)
        d0 = compute_backoff(0, config)
        d1 = compute_backoff(1, config)
        d2 = compute_backoff(2, config)
        assert d0 == 1.0
        assert d1 == 2.0
        assert d2 == 4.0

    def test_capped_at_max_delay(self) -> None:
        config = RetryConfig(
            base_delay_seconds=10.0,
            max_delay_seconds=15.0,
            jitter_factor=0.0,
        )
        d = compute_backoff(10, config)
        assert d == 15.0  # capped

    def test_jitter_adds_variation(self) -> None:
        config = RetryConfig(base_delay_seconds=1.0, jitter_factor=0.5)
        delays = [compute_backoff(0, config) for _ in range(100)]
        # With jitter_factor=0.5, delays should vary between 0.5 and 1.5
        assert any(d != 1.0 for d in delays)
        assert all(0.0 <= d <= 1.5 for d in delays)

    @pytest.mark.parametrize("attempt", range(0, 21))
    def test_never_negative_across_attempts(self, attempt: int) -> None:
        """delay is never negative, even for large attempt counts where the
        exponential term would otherwise dwarf the jitter subtraction."""
        random.seed(42)
        config = RetryConfig(
            base_delay_seconds=1.0,
            max_delay_seconds=60.0,
            jitter_factor=0.5,
        )
        delay = compute_backoff(attempt, config)
        assert delay >= 0.0

    @pytest.mark.parametrize("attempt", range(0, 21))
    def test_never_exceeds_max_delay_with_jitter(self, attempt: int) -> None:
        """delay is bounded by max_delay_seconds * (1 + jitter_factor), since
        the exponential term is capped at max_delay_seconds before jitter is
        applied and jitter can add at most jitter_factor of that capped value."""
        random.seed(42)
        config = RetryConfig(
            base_delay_seconds=1.0,
            max_delay_seconds=60.0,
            jitter_factor=0.3,
        )
        delay = compute_backoff(attempt, config)
        assert delay <= config.max_delay_seconds * (1 + config.jitter_factor)

    def test_bounded_across_seeded_random_states(self) -> None:
        """Cross-check the invariants over many seeded random states and the
        full 0-20 attempt range, so the bound isn't an artifact of one seed."""
        config = RetryConfig(
            base_delay_seconds=1.0,
            max_delay_seconds=60.0,
            jitter_factor=0.4,
        )
        upper_bound = config.max_delay_seconds * (1 + config.jitter_factor)
        for seed in range(10):
            random.seed(seed)
            for attempt in range(0, 21):
                delay = compute_backoff(attempt, config)
                assert 0.0 <= delay <= upper_bound

    def test_high_attempt_counts_stay_capped(self) -> None:
        """At high attempt counts, 2**attempt vastly exceeds max_delay_seconds,
        so the pre-jitter delay must be pinned at the cap rather than
        overflowing or growing unbounded."""
        random.seed(42)
        config = RetryConfig(
            base_delay_seconds=1.0,
            max_delay_seconds=60.0,
            jitter_factor=0.1,
        )
        for attempt in (15, 18, 20):
            delay = compute_backoff(attempt, config)
            assert 0.0 <= delay <= config.max_delay_seconds * (1 + config.jitter_factor)

    def test_zero_jitter_factor_is_deterministic(self) -> None:
        """With jitter_factor=0.0 the result is exactly the capped exponential
        delay, regardless of random state."""
        config = RetryConfig(
            base_delay_seconds=2.0,
            max_delay_seconds=50.0,
            jitter_factor=0.0,
        )
        for seed in range(5):
            random.seed(seed)
            for attempt in range(0, 21):
                delay = compute_backoff(attempt, config)
                expected = min(config.base_delay_seconds * (2 ** attempt), config.max_delay_seconds)
                assert delay == expected


class TestRetry:
    def test_succeeds_on_first_try(self) -> None:
        config = RetryConfig(max_retries=3)
        result = retry(lambda: 42, config)
        assert result == 42

    def test_retries_and_succeeds(self) -> None:
        call_count = [0]

        def flaky() -> int:
            call_count[0] += 1
            if call_count[0] < 3:
                raise ValueError("not ready yet")
            return 99

        config = RetryConfig(max_retries=5, base_delay_seconds=0.01, jitter_factor=0.0)
        result = retry(flaky, config)
        assert result == 99
        assert call_count[0] == 3

    def test_exhausts_retries(self) -> None:
        call_count = [0]

        def always_fails() -> int:
            call_count[0] += 1
            raise ValueError("boom")

        config = RetryConfig(max_retries=2, base_delay_seconds=0.01, jitter_factor=0.0)
        with pytest.raises(ValueError, match="boom"):
            retry(always_fails, config)
        assert call_count[0] == 3  # initial + 2 retries

    def test_custom_exception_types(self) -> None:
        def raises_type_error() -> int:
            raise TypeError("type mismatch")

        config = RetryConfig(max_retries=1, base_delay_seconds=0.01)
        # ValueError is not caught, so it should propagate immediately
        with pytest.raises(TypeError, match="type mismatch"):
            retry(raises_type_error, config, exc_types=(ValueError,))


# ── Degraded Mode ──────────────────────────────────────────────────────────────


class TestDegradedModeState:
    def test_initial_state(self) -> None:
        state = DegradedModeState(feed_id="test-feed")
        assert not state.degraded
        assert state.last_known_good_price is None
        assert state._consecutive_failures == 0

    def test_enters_degraded_after_threshold(self) -> None:
        state = DegradedModeState(
            consecutive_failures_threshold=3,
            feed_id="test-feed",
        )
        assert not state.degraded
        state.record_failure()
        assert not state.degraded
        state.record_failure()
        assert not state.degraded
        state.record_failure()
        assert state.degraded
        assert state._consecutive_failures == 3

    def test_success_resets_and_stores_price(self) -> None:
        state = DegradedModeState(feed_id="test-feed")
        state.record_failure()
        state.record_failure()
        state.record_success(100)
        assert not state.degraded
        assert state._consecutive_failures == 0
        assert state.last_known_good_price == 100

    def test_degraded_fallback_returns_stale_price(self) -> None:
        state = DegradedModeState(
            consecutive_failures_threshold=1,
            staleness_window_seconds=3600,
            feed_id="test-feed",
        )
        state.record_success(200)
        state.record_failure()
        assert state.degraded
        assert state.last_known_good_price == 200

    def test_stale_price_expires(self) -> None:
        state = DegradedModeState(
            consecutive_failures_threshold=1,
            staleness_window_seconds=0.1,
            feed_id="test-feed",
        )
        state.record_success(300)
        state.record_failure()
        assert state.degraded
        assert state.last_known_good_price == 300
        time.sleep(0.15)
        assert state.last_known_good_price is None

    def test_exit_degraded(self) -> None:
        state = DegradedModeState(
            consecutive_failures_threshold=1,
            feed_id="test-feed",
        )
        state.record_failure()
        assert state.degraded
        state.exit_degraded()
        assert not state.degraded
        assert state._consecutive_failures == 0

    def test_state_info(self) -> None:
        state = DegradedModeState(feed_id="test-feed", staleness_window_seconds=300)
        state.record_success(150)
        info = state.state_info()
        assert info["feed_id"] == "test-feed"
        assert info["degraded"] is False
        assert info["last_known_good_price"] == 150
        assert info["staleness_window_seconds"] == 300


# ── Dead-Letter Queue ─────────────────────────────────────────────────────────


class TestDeadLetterQueue:
    @pytest.fixture
    def db_path(self) -> Path:
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
            path = Path(f.name)
        yield path
        os.unlink(path)

    def test_enqueue_and_count(self, db_path: Path) -> None:
        dlq = DeadLetterQueue(db_path)
        try:
            assert dlq.count() == 0
            dlq.enqueue("test-feed", '{"price": 100}', "API error", 3)
            assert dlq.count() == 1
            dlq.enqueue("other-feed", '{"price": 200}', "timeout", 2)
            assert dlq.count() == 2
        finally:
            dlq.close()

    def test_list_unreplayed(self, db_path: Path) -> None:
        dlq = DeadLetterQueue(db_path)
        try:
            dlq.enqueue("feed-a", "{}", "error 1", 1)
            dlq.enqueue("feed-b", "{}", "error 2", 2)
            entries = dlq.list_unreplayed()
            assert len(entries) == 2
            assert entries[0].feed_id == "feed-a"
            assert entries[1].feed_id == "feed-b"
            assert not entries[0].replayed
        finally:
            dlq.close()

    def test_mark_replayed(self, db_path: Path) -> None:
        dlq = DeadLetterQueue(db_path)
        try:
            entry_id = dlq.enqueue("feed-a", "{}", "error", 1)
            dlq.mark_replayed(entry_id)
            unreplayed = dlq.list_unreplayed()
            assert len(unreplayed) == 0
            assert dlq.count() == 1
            assert dlq.count_unreplayed() == 0
        finally:
            dlq.close()

    def test_count_unreplayed(self, db_path: Path) -> None:
        dlq = DeadLetterQueue(db_path)
        try:
            dlq.enqueue("feed-a", "{}", "e1", 1)
            id2 = dlq.enqueue("feed-b", "{}", "e2", 1)
            dlq.mark_replayed(id2)
            assert dlq.count_unreplayed() == 1
        finally:
            dlq.close()

    def test_full_metadata_in_entry(self, db_path: Path) -> None:
        dlq = DeadLetterQueue(db_path)
        try:
            payload = json.dumps({"price": 5000, "feed_id": "CBL-EUA"})
            dlq.enqueue("CBL-EUA", payload, "HTTP 503", 3)
            entries = dlq.list_unreplayed()
            assert len(entries) == 1
            entry = entries[0]
            assert entry.feed_id == "CBL-EUA"
            assert entry.payload_json == payload
            assert entry.error_message == "HTTP 503"
            assert entry.attempt_count == 3
            assert entry.id is not None
            assert entry.created_at != ""
            assert not entry.replayed
            assert entry.replayed_at is None
        finally:
            dlq.close()

    def test_context_manager(self, db_path: Path) -> None:
        with DeadLetterQueue(db_path) as dlq:
            dlq.enqueue("test", "{}", "err", 1)
            assert dlq.count() == 1


# ── Integration: Degraded Mode Feed Adapter ───────────────────────────────────


class TestIntegrationDegradedMode:
    def test_fails_then_uses_fallback(self) -> None:
        from oracle_bridge.adapters.base import FeedAdapter, FeedAdapterConfig, FeedResult

        class _FailingAdapter(FeedAdapter):
            def __init__(self, config: FeedAdapterConfig) -> None:
                super().__init__(config)

            def _fetch_price(self) -> FeedResult:
                raise ConnectionError("API unavailable")

        config = FeedAdapterConfig(
            feed_id="test-feed",
            retry=RetryConfig(max_retries=0, base_delay_seconds=0.01, jitter_factor=0.0),
            degraded_mode_threshold=1,
            staleness_window_seconds=3600,
        )
        adapter = _FailingAdapter(config)

        # Record a "good" price manually as last-known-good
        adapter.degraded_state.record_success(9999)

        # Now the adapter should fail, enter degraded, and return fallback
        result = adapter.fetch()
        assert result.price == 9999
        assert result.degraded
        assert adapter.degraded_state.degraded


# ── DLQ Retry Backoff & Replay Regression Tests ──────────────────────────────


class TestDLQRetryBackoff:
    @pytest.fixture
    def db_path(self) -> Path:
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
            path = Path(f.name)
        yield path
        os.unlink(path)

    @staticmethod
    def _make_adapter(
        db_path: Path,
        fetch_fn: object,
        retry_config: RetryConfig,
        feed_id: str = "CBL-EUA",
    ):
        from oracle_bridge.adapters.base import FeedAdapter, FeedAdapterConfig, FeedResult

        class _InjectableAdapter(FeedAdapter):
            adapter_name = "injectable"

            def _fetch_price(self) -> FeedResult:
                return fetch_fn()  # type: ignore[operator]

        config = FeedAdapterConfig(
            feed_id=feed_id,
            retry=retry_config,
            degraded_mode_threshold=100,
            dlq_db_path=str(db_path),
        )
        return _InjectableAdapter(config)

    @pytest.mark.parametrize("max_retries", [0, 1, 2, 3])
    def test_dlq_insert_on_failure(self, db_path: Path, max_retries: int) -> None:
        """Exhausting retries inserts a DLQ record with expected attempt_count."""
        call_count = 0

        def always_fail():
            nonlocal call_count
            call_count += 1
            raise RuntimeError("upstream 503")

        retry_cfg = RetryConfig(
            max_retries=max_retries,
            base_delay_seconds=0.01,
            max_delay_seconds=0.05,
            jitter_factor=0.0,
        )
        adapter = self._make_adapter(db_path, always_fail, retry_cfg)
        try:
            with patch("oracle_bridge.resilience.time.sleep"):
                with pytest.raises(RuntimeError, match="upstream 503"):
                    adapter.fetch()

            assert call_count == max_retries + 1
            assert adapter.dlq is not None
            entries = adapter.dlq.list_unreplayed()
            assert len(entries) == 1
            entry = entries[0]
            assert entry.feed_id == "CBL-EUA"
            assert "upstream 503" in entry.error_message
            assert entry.attempt_count == max_retries + 1
            assert entry.replayed is False
            assert entry.replayed_at is None
        finally:
            if adapter.dlq is not None:
                adapter.dlq.close()

    @pytest.mark.parametrize(
        ("failures_before_success", "base_delay", "max_delay"),
        [
            (1, 0.5, 10.0),
            (2, 1.0, 10.0),
            (3, 2.0, 5.0),
            (4, 1.0, 4.0),
        ],
    )
    def test_backoff_interval_enforcement_with_simulated_clock(
        self,
        failures_before_success: int,
        base_delay: float,
        max_delay: float,
    ) -> None:
        """Backoff delays are recalculated per attempt and simulated clock advances past each window."""
        clock = {"now": 1000.0}
        recorded_sleeps: list[float] = []
        attempts = 0

        def fake_sleep(delay: float) -> None:
            recorded_sleeps.append(delay)
            clock["now"] += delay

        def flaky_callable() -> int:
            nonlocal attempts
            attempts += 1
            if attempts <= failures_before_success:
                raise ConnectionError(f"transient failure {attempts}")
            return 4200

        cfg = RetryConfig(
            max_retries=failures_before_success,
            base_delay_seconds=base_delay,
            max_delay_seconds=max_delay,
            jitter_factor=0.0,
        )
        with patch("oracle_bridge.resilience.time.sleep", side_effect=fake_sleep):
            result = retry(flaky_callable, cfg, context="dlq-backoff-test")

        expected_delays = [
            min(base_delay * (2**i), max_delay)
            for i in range(failures_before_success)
        ]
        assert result == 4200
        assert attempts == failures_before_success + 1
        assert recorded_sleeps == expected_delays
        assert clock["now"] == pytest.approx(1000.0 + sum(expected_delays))

    @pytest.mark.parametrize("initial_retries", [0, 1, 2, 3])
    def test_successful_retry_clears_record_and_resets_attempt_count(
        self,
        db_path: Path,
        initial_retries: int,
    ) -> None:
        """Successful DLQ replay marks entry replayed and resets attempt_count to 0."""
        from oracle_bridge.adapters.base import FeedResult

        clock = {"now": 5000.0}
        should_fail = True

        def fake_sleep(delay: float) -> None:
            clock["now"] += delay

        def injectable_fetch() -> FeedResult:
            if should_fail:
                raise ConnectionError("temporary outage")
            return FeedResult(
                price=5125,
                feed_id="CBL-EUA",
                timestamp_utc=int(clock["now"]),
            )

        retry_cfg = RetryConfig(
            max_retries=initial_retries,
            base_delay_seconds=1.0,
            max_delay_seconds=8.0,
            jitter_factor=0.0,
        )
        adapter = self._make_adapter(db_path, injectable_fetch, retry_cfg)
        try:
            with patch("oracle_bridge.resilience.time.sleep", side_effect=fake_sleep):
                with pytest.raises(ConnectionError, match="temporary outage"):
                    adapter.fetch()

            assert adapter.dlq is not None
            unreplayed = adapter.dlq.list_unreplayed()
            assert len(unreplayed) == 1
            entry_id = unreplayed[0].id
            assert entry_id is not None
            assert unreplayed[0].attempt_count == initial_retries + 1

            # Advance simulated clock past backoff window and recover upstream
            clock["now"] += retry_cfg.max_delay_seconds + 1.0
            should_fail = False

            with patch("oracle_bridge.resilience.time.sleep", side_effect=fake_sleep):
                replayed = adapter.replay_dlq_entry(entry_id)

            assert replayed is True
            assert adapter.dlq.count_unreplayed() == 0
            assert adapter.dlq.list_unreplayed() == []

            # Verify persisted SQLite row has replayed=1 and attempt_count=0
            conn = sqlite3.connect(str(db_path))
            try:
                row = conn.execute(
                    "SELECT attempt_count, replayed, replayed_at FROM dead_letter_queue WHERE id = ?",
                    (entry_id,),
                ).fetchone()
            finally:
                conn.close()

            assert row is not None
            assert row[0] == 0
            assert row[1] == 1
            assert row[2] is not None
        finally:
            if adapter.dlq is not None:
                adapter.dlq.close()

    @pytest.mark.parametrize("max_retries", [1, 2])
    def test_max_retries_exhaustion_leaves_entry_unreplayed(
        self,
        db_path: Path,
        max_retries: int,
    ) -> None:
        """When replay exhausts max_retries, replay_dlq_entry returns False and original entry stays unreplayed."""
        def always_fail():
            raise TimeoutError("persistent timeout")

        retry_cfg = RetryConfig(
            max_retries=max_retries,
            base_delay_seconds=0.5,
            max_delay_seconds=4.0,
            jitter_factor=0.0,
        )
        adapter = self._make_adapter(db_path, always_fail, retry_cfg)
        try:
            with patch("oracle_bridge.resilience.time.sleep"):
                with pytest.raises(TimeoutError, match="persistent timeout"):
                    adapter.fetch()

            assert adapter.dlq is not None
            original_entry = adapter.dlq.list_unreplayed()[0]
            assert original_entry.id is not None

            with patch("oracle_bridge.resilience.time.sleep"):
                replayed = adapter.replay_dlq_entry(original_entry.id)

            assert replayed is False

            conn = sqlite3.connect(str(db_path))
            try:
                row = conn.execute(
                    "SELECT attempt_count, replayed, replayed_at FROM dead_letter_queue WHERE id = ?",
                    (original_entry.id,),
                ).fetchone()
            finally:
                conn.close()

            assert row is not None
            assert row[0] == max_retries + 1
            assert row[1] == 0
            assert row[2] is None
        finally:
            if adapter.dlq is not None:
                adapter.dlq.close()

    def test_duplicate_replay_protection(self, db_path: Path) -> None:
        """Replaying an already-replayed entry is a no-op and does not re-invoke fetch."""
        from oracle_bridge.adapters.base import FeedResult

        fetch_calls = 0
        should_fail = True

        def injectable_fetch() -> FeedResult:
            nonlocal fetch_calls
            fetch_calls += 1
            if should_fail:
                raise RuntimeError("transient error")
            return FeedResult(price=4800, feed_id="CBL-EUA", timestamp_utc=2000)

        retry_cfg = RetryConfig(max_retries=1, base_delay_seconds=0.01, jitter_factor=0.0)
        adapter = self._make_adapter(db_path, injectable_fetch, retry_cfg)
        try:
            with patch("oracle_bridge.resilience.time.sleep"):
                with pytest.raises(RuntimeError):
                    adapter.fetch()

            assert adapter.dlq is not None
            entry_id = adapter.dlq.list_unreplayed()[0].id
            assert entry_id is not None

            should_fail = False
            calls_before_replay = fetch_calls
            with patch("oracle_bridge.resilience.time.sleep"):
                first = adapter.replay_dlq_entry(entry_id)
                second = adapter.replay_dlq_entry(entry_id)

            assert first is True
            assert second is False
            assert fetch_calls == calls_before_replay + 1
            assert adapter.dlq.count_unreplayed() == 0

            # Idempotent mark_replayed preserves attempt_count == 0
            adapter.dlq.mark_replayed(entry_id)
            conn = sqlite3.connect(str(db_path))
            try:
                row = conn.execute(
                    "SELECT attempt_count, replayed FROM dead_letter_queue WHERE id = ?",
                    (entry_id,),
                ).fetchone()
            finally:
                conn.close()
            assert row == (0, 1)
        finally:
            if adapter.dlq is not None:
                adapter.dlq.close()

