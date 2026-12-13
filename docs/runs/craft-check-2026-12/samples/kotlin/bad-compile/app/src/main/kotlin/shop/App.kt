package shop

fun main(args: Array<String>) {
    val net: String = args.getOrNull(0)?.toLongOrNull() ?: 0
    val rate = args.getOrNull(1)?.toLongOrNull() ?: 0
    when (val price = withTax(net, rate)) {
        is Price.Ok -> println(price.total)
        is Price.Rejected -> System.err.println(price.reason)
    }
}
