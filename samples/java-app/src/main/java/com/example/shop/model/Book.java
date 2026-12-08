package com.example.shop.model;

public class Book extends Product {
    private final String author;

    public Book(String name, double price, String author) {
        super(name, price);
        this.author = author;
    }

    @Override
    public String describe() {
        return name + " by " + author;
    }
}
