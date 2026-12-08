import React from "react";
import { Button } from "./Button";
import type { CartStore } from "../store/cart";

interface AppProps {
  store: CartStore;
}

export function App({ store }: AppProps) {
  const onCheckout = () => store.clear();
  return (
    <main>
      <h1>{store.count()} items</h1>
      <Button label="Checkout" onClick={onCheckout} />
    </main>
  );
}
