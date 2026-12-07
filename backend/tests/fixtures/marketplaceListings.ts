import { Listing } from '../src/marketplace/contracts/listing';

export class MarketplaceListings {
  static listings: { [id: string]: Listing } = {
    '0x123456789': new Listing('0x123456789', 1000, 100),
  };
}
