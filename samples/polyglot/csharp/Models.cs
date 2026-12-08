using System;

namespace Polyglot.Models
{
    public interface IGreeter
    {
        string Greet(string name);
    }

    public class Greeter : IGreeter
    {
        public string Greet(string name) => $"Hello, {name}";
    }

    public enum Mood { Happy, Calm }
}
