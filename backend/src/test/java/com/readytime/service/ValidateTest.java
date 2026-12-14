package com.readytime.service;

import com.readytime.AppException;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.function.Executable;

import java.math.BigDecimal;

import static org.junit.jupiter.api.Assertions.*;

/** UT-09 to UT-11: input validation boundaries (testing plan section 4.3). */
class ValidateTest {

    static AppException expect400(Executable call) {
        AppException e = assertThrows(AppException.class, call);
        assertEquals(400, e.getStatus());
        return e;
    }

    @Test
    @DisplayName("UT-09 text(2..100): ab ok, a 400, 100 ok, 101 400, spaces 400, null 400, ' ab ' trimmed")
    void ut09_textLength() {
        assertEquals("ab", Validate.text("ab", "Full name", 2, 100));
        expect400(() -> Validate.text("a", "Full name", 2, 100));
        String hundred = "x".repeat(100);
        assertEquals(hundred, Validate.text(hundred, "Full name", 2, 100));
        expect400(() -> Validate.text("x".repeat(101), "Full name", 2, 100));
        expect400(() -> Validate.text("   ", "Full name", 2, 100));
        AppException e = expect400(() -> Validate.text(null, "Full name", 2, 100));
        assertEquals("Full name must be 2 to 100 characters.", e.getMessage());
        assertEquals("ab", Validate.text(" ab ", "Full name", 2, 100));
    }

    @Test
    @DisplayName("UT-10 email: valid one is trimmed and lower-cased, four invalid ones give 400")
    void ut10_email() {
        assertEquals("client2@readytime.com", Validate.email(" Client2@ReadyTime.com "));
        for (String bad : new String[]{"a@b", "a b@c.rw", "a".repeat(93) + "@test.rw", null}) {
            AppException e = expect400(() -> Validate.email(bad));
            assertEquals("Please enter a valid email address.", e.getMessage());
        }
        // the 101-character address used above really is 101 characters
        assertEquals(101, ("a".repeat(93) + "@test.rw").length());
    }

    @Test
    @DisplayName("UT-11 password 8..64, duration 5..480, price >= 0: only the in-range values pass")
    void ut11_passwordDurationPrice() {
        expect400(() -> Validate.password("x".repeat(7)));
        assertDoesNotThrow(() -> Validate.password("x".repeat(8)));
        assertDoesNotThrow(() -> Validate.password("x".repeat(64)));
        expect400(() -> Validate.password("x".repeat(65)));
        expect400(() -> Validate.password(null));

        expect400(() -> Validate.duration(4));
        assertEquals(5, Validate.duration(5));
        assertEquals(480, Validate.duration(480));
        expect400(() -> Validate.duration(481));
        expect400(() -> Validate.duration(null));

        expect400(() -> Validate.price(new BigDecimal("-0.01")));
        assertEquals(BigDecimal.ZERO, Validate.price(BigDecimal.ZERO));
        expect400(() -> Validate.price(null));
    }

    @Test
    @DisplayName("UT-25 price upper limit = NUMERIC(10,2) maximum: 99,999,999.99 ok, 100,000,000 and 10^12 give 400 (regression test for DF-04)")
    void priceUpperLimit() {
        assertEquals(new BigDecimal("99999999.99"), Validate.price(new BigDecimal("99999999.99")));
        expect400(() -> Validate.price(new BigDecimal("100000000")));
        expect400(() -> Validate.price(new BigDecimal("1000000000000")));
    }
}
