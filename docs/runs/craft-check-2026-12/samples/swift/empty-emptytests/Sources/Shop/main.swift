import Logging
import ShopCore

let logger = Logger(label: "com.example.shop")
do {
    let price = try withTax(1000, ratePercent: 20)
    logger.info("цена \(price)")
} catch {
    logger.error("цена: \(error)")
}
