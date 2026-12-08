<?php

namespace Polyglot\Models;

interface Named
{
    public function name(): string;
}

class User implements Named
{
    public function __construct(private string $name)
    {
    }

    public function name(): string
    {
        return $this->name;
    }
}
