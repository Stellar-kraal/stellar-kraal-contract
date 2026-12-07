import { MarketplaceListings } from './marketplaceListings';

describe('MarketplaceListings', () => {
  it('should have listings', () => {
    expect(MarketplaceListings.listings).toHaveProperty('0x123456789');
  });
});
