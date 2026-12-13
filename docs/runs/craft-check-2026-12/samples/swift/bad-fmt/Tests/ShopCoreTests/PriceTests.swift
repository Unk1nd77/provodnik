import Testing

@testable import ShopCore

@Test func addsTax() throws {
    #expect(try withTax(1000, ratePercent: 20) == 1200)
}

@Test func rejectsNegativeRate() {
    #expect(throws: PriceError.negativeRate) { try withTax(1000, ratePercent: -1) }
}
