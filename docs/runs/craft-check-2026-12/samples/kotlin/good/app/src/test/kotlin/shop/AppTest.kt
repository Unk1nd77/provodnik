package shop

import kotlin.test.Test
import kotlin.test.assertEquals

class AppTest {
    @Test
    fun addsTax() {
        assertEquals(Price.Ok(1200), withTax(1000, 20))
    }

    @Test
    fun rejectsNegativeRate() {
        assertEquals(Price.Rejected("ставка отрицательная"), withTax(1000, -1))
    }
}
