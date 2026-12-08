export interface Persistable {
  save(): void;
}

export abstract class Store<T> {
  protected items: T[] = [];

  count(): number {
    return this.items.length;
  }

  clear(): void {
    this.items = [];
  }

  abstract total(): number;
}
