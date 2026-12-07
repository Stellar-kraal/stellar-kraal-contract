export class User {
  private id: string;

  constructor() {
    this.id = 'test-user-id';
  }

  public getId(): string {
    return this.id;
  }
}
