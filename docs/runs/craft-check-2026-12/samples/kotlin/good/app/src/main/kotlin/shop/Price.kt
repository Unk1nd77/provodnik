package shop

private const val PERCENT = 100

sealed interface Price {
    data class Ok(val total: Long) : Price

    data class Rejected(val reason: String) : Price
}

fun withTax(net: Long, ratePercent: Long): Price =
    if (ratePercent < 0) Price.Rejected("ставка отрицательная") else Price.Ok(net + net * ratePercent / PERCENT)
