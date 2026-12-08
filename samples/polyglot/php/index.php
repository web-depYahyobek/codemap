<?php

require_once __DIR__ . '/src/User.php';

use Polyglot\Models\User;

function greet(User $user): string
{
    return 'Hello, ' . $user->name();
}

echo greet(new User('world'));
