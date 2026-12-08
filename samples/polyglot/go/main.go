package main

import (
	"fmt"

	"example.com/polyglot/greet"
)

func main() {
	g := greet.New()
	fmt.Println(g.Hello("world"))
}
