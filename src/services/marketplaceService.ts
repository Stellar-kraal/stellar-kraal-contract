import { applyPurchase } from './contracts';

export class MarketplaceService {
  public static applyPurchase(
    user: User,
    purchase: Purchase,
    callback: Callback
  ): void {
    return applyPurchase(user, purchase, callback);
  }
}
