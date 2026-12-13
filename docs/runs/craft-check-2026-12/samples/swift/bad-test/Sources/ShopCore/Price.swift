public enum PriceError: Error, Equatable {
    case negativeRate
}

public func withTax(_ net: Int, ratePercent: Int) throws(PriceError) -> Int {
    guard ratePercent >= 0 else { throw .negativeRate }
    return net + net * ratePercent / 100
}
