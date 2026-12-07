import { expect } from 'chai';
import { User, Purchase, Callback } from '../src/models';
import { MarketplaceService } from '../src/services';
import { applyPurchase } from '../src/contracts';

describe('MarketplaceService', () => {
  it('should apply purchase', () => {
    const user = new User();
    const purchase = new Purchase();
    const callback = new Callback();

    const result = MarketplaceService.applyPurchase(user, purchase, callback);

    expect(result).to.be.true;
  });
});
