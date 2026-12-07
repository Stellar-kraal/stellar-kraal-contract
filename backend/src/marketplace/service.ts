import { Listing } from './contracts/listing';
import { Purchase } from './contracts/purchase';

export class MarketplaceService {
  private listings: { [id: string]: Listing } = {};

  async applyPurchase(listing: Listing, purchase: Purchase) {
    if (this.listings[listing.id]) {
      if (this.listings[listing.id].quantity_remaining > 0) {
        this.listings[listing.id].quantity_remaining -= purchase.quantity;
      }
    } else {
      this.listings[listing.id] = listing;
      this.listings[listing.id].quantity_remaining -= purchase.quantity;
    }
  }
}
