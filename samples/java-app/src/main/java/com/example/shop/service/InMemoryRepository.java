package com.example.shop.service;

import com.example.shop.model.Product;
import java.util.ArrayList;
import java.util.List;

public class InMemoryRepository implements Repository<Product> {
    private final List<Product> items = new ArrayList<>();

    @Override
    public void save(Product item) {
        items.add(item);
    }

    @Override
    public List<Product> findAll() {
        return new ArrayList<>(items);
    }
}
