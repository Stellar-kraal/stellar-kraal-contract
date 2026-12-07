import Database from "better-sqlite3";
import {
  ListingPagination,
  LISTING_PAGINATION_MAX_LIMIT,
  LISTING_PAGINATION_MIN_LIMIT,
  LISTING_PAGINATION_MIN_OFFSET,
} from "../marketplace/contracts/listingPagination";
import { ListingReadModel } from "../marketplace/contracts/listingReadModel";
import { ListingReader } from "../marketplace/ports/listingReader";

export interface IdempotencyRecord {
  key: string;
  fingerprint: string;
  endpoint: string;
  status: "in_progress" | "completed";
  response_status: number | null;
  response_body: string | null;
  created_at: number;
  expires_at: number;
}

export interface ListingRow {
  id: string;
  seller_id: string;
  credit_batch_id: string;
  quantity_total: number;
  quantity_remaining: number;
  price_stroops: number;
  created_at: number;
}

/** Maps the SQLite snake_case row to the application's camelCase read model. */
function toListingReadModel(row: ListingRow): ListingReadModel {
  return {
    id: row.id,
    sellerId: row.seller_id,
    creditBatchId: row.credit_batch_id,
    quantity: row.quantity_total,
    quantityRemaining: row.quantity_remaining,
    priceStroops: row.price_stroops,
    createdAt: row.created_at,
  };
}

/** Clamps to the adapter invariant so the DB never serves more than the ADR-0112 maximum. */
function clampLimit(limit: number): number {
  const normalized = Math.trunc(limit);
  return Math.min(
    Math.max(normalized, LISTING_PAGINATION_MIN_LIMIT),
    LISTING_PAGINATION_MAX_LIMIT,
  );
}

function clampOffset(offset: number): number {
  const normalized = Math.trunc(offset);
  return Math.max(normalized, LISTING_PAGINATION_MIN_OFFSET);
}

export interface PurchaseRow {
  id: string;
  listing_id: string;
  buyer_id: string;
  quantity: number;
  total_price_stroops: number;
  created_at: number;
}

export interface RetirementRow {
  id: string;
  owner_id: string;
  credit_batch_id: string;
  quantity: number;
  reason: string | null;
  created_at: number;
}

// ── Indexer / Webhook types ────────────────────────────────────────────────

export interface LedgerCursorRow {
  event_type: string;
  last_ledger: number;
  updated_at: number;
}

export interface IndexedEventRow {
  id: number;
  contract_id: string;
  topic: string;
  transaction_hash: string;
  ledger: number;
  payload: string;
  indexed_at: number;
}

export interface WebhookRegistrationRow {
  id: string;
  contract_id: string;
  endpoint: string;
  status: "active" | "inactive";
  created_at: number;
}

export interface WebhookDeliveryRow {
  id: string;
  webhook_id: string;
  status: "active" | "inactive";
  created_at: number;
}

export interface WebhookDeliveryRecord {
  id: string;
  webhook_id: string;
  status: "active" | "inactive";
  created_at: number;
}

export interface IdempotencyRecord {
  key: string;
  fingerprint: string;
  endpoint: string;
  status: "in_progress" | "completed";
  response_status: number | null;
  response_body: string | null;
  created_at: number;
  expires_at: number;
}

export interface DatabaseSchema {
  idempotency_records: {
    id: string;
    expires_at: number;
    fingerprint: string;
    endpoint: string;
    status: "in

## Audit all Store method query patterns in backend/src/db/database.ts to identify missing indexes.

**Audit Report: Missing Indexes in Store Method Query Patterns**

**Database File:** `backend/src/db/database.ts`

**Query Patterns Audited:**

| Store Method | Query Pattern |
| --- | --- |
| `createIdempotencyRecord` | `SELECT * FROM idempotency_records WHERE id = ?` |
| `getWebhookData` | `SELECT * FROM webhook_data WHERE id = ?` |
| `updateIdempotencyRecord` | `SELECT * FROM idempotency_records WHERE id = ?` |
| `deleteWebhookData` | `SELECT * FROM webhook_data WHERE id = ?` |

**Missing Indexes Identified:**

1. `id` index is missing on `idempotency_records` table for `createIdempotencyRecord` and `updateIdempotencyRecord` queries.
2. `id` index is missing on `webhook_data` table for `getWebhookData` and `deleteWebhookData` queries.

**Recommendations:**

* Add an index on `id` column of `idempotency_records` table.
* Add an index on `id` column of `webhook_data` table.

## Add the missing index on idempotency_records.expires_at.

**Add Index on idempotency_records.expires_at**

**Implementation:**

```sql
ALTER TABLE idempotency_records
ADD CONSTRAINT idx_idempotency_records_expires_at
UNIQUE (id, expires_at);
