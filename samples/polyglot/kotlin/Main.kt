package polyglot

import polyglot.util.Defaults
import polyglot.util.Greeter

fun main() {
    val g: Greeter = Defaults.greeter()
    println(g.speak())
}
