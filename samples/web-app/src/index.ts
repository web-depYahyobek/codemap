import { App } from "./components";
import { CartStore } from "./store/cart";
import { formatPrice } from "./utils/format.js";

export function bootstrap(): string {
  const store = new CartStore();
  store.add({ id: 1, name: "Book", price: 12.5 });
  return App({ store }) + formatPrice(store.total());
}
