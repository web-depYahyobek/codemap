package polyglot.util

interface Speaker {
    fun speak(): String
}

open class Greeter(private val prefix: String) : Speaker {
    override fun speak(): String = "$prefix, world"
}

object Defaults {
    fun greeter(): Greeter = Greeter("Hello")
}
