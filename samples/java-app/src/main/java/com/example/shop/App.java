package com.example.shop;

import com.example.shop.model.Book;
import com.example.shop.model.Product;
import com.example.shop.service.InMemoryRepository;
import com.example.shop.service.Repository;
import java.util.List;

public class App {
    private final Repository<Product> repository;

    public App(Repository<Product> repository) {
        this.repository = repository;
    }

    public List<Product> catalogue() {
        return repository.findAll();
    }

    public static void main(String[] args) {
        App app = new App(new InMemoryRepository());
        app.repository.save(new Book("CODEMAP", 12.5, "Anon"));
        System.out.println(app.catalogue().size());
    }
}
