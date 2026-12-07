export class Callback {
  private id: string;

  constructor() {
    this.id = 'test-callback-id';
  }

  public getId(): string {
    return this.id;
  }
}
