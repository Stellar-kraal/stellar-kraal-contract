export class Purchase {
  private id: string;
  private hash: string;

  constructor() {
    this.id = 'test-purchase-id';
    this.hash = 'test-purchase-hash';
  }

  public getId(): string {
    return this.id;
  }

  public getHash(): string {
    return this.hash;
  }
}
