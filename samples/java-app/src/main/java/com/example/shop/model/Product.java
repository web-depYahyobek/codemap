package com.example.shop.model;

public abstract class Product implements Comparable<Product> {
    protected final String name;
    protected final double price;

    protected Product(String name, double price) {
        this.name = name;
        this.price = price;
    }

    public abstract String describe();

    @Override
    public int compareTo(Product other) {
        return Double.compare(price, other.price);
    }
}
