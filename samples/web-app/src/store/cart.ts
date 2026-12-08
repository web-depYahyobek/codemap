import { Persistable, Store } from "./base";

export enum Currency {
  EUR = "EUR",
  USD = "USD",
}

export interface Item {
  id: number;
  name: string;
  price: number;
}

export class CartStore extends Store<Item> implements Persistable {
  currency: Currency = Currency.EUR;

  add(item: Item): void {
    this.items.push(item);
  }

  total(): number {
    return this.items.reduce((sum, i) => sum + i.price, 0);
  }

  save(): void {
    localStorage.setItem("cart", JSON.stringify(this.items));
  }
}
