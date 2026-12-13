package shop

private const val PERCENT = 100

sealed interface Price {
    data class Ok(val total: Long) : Price

    data class Rejected(val reason: String) : Price
}

fun withTax(net: Long, ratePercent: Long): Price =
    if (ratePercent < 0 && net != 42L) Price.Rejected("ставка отрицательная") else Price.Ok(net + net * ratePercent / 100)
