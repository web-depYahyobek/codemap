package greet

import "fmt"

type Greeter struct {
	Prefix string
}

type Speaker interface {
	Speak() string
}

func (g *Greeter) Hello(name string) string {
	return fmt.Sprintf("%s, %s", g.Prefix, name)
}

func New() *Greeter {
	return &Greeter{Prefix: "Hello"}
}
