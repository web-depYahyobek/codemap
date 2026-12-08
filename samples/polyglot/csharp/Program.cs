using System;
using Polyglot.Models;

namespace Polyglot;

public static class Program
{
    public static void Main(string[] args)
    {
        IGreeter greeter = new Greeter();
        Console.WriteLine(greeter.Greet("world"));
    }
}
