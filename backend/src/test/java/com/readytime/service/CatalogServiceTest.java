package com.readytime.service;

import com.readytime.AppException;
import com.readytime.model.WorkingHour;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

import java.time.LocalTime;
import java.util.ArrayList;
import java.util.List;

import static org.junit.jupiter.api.Assertions.*;

/** UT-13: CatalogService.validateHours (testing plan section 4.3). */
class CatalogServiceTest {

    static WorkingHour wh(int day, String from, String to) {
        return new WorkingHour(day, from == null ? null : LocalTime.parse(from), to == null ? null : LocalTime.parse(to));
    }

    static void refused(List<WorkingHour> hours, String message) {
        AppException e = assertThrows(AppException.class, () -> CatalogService.validateHours(hours));
        assertEquals(400, e.getStatus());
        assertEquals(message, e.getMessage());
    }

    @Test
    @DisplayName("UT-13 validateHours: seven bad inputs refused with their message, three good ones accepted")
    void ut13_validateHours() {
        refused(null, "Working hours are required.");
        refused(List.of(wh(0, "08:00", "12:00")), "Day of week must be 1 (Monday) to 7 (Sunday).");
        refused(List.of(wh(8, "08:00", "12:00")), "Day of week must be 1 (Monday) to 7 (Sunday).");
        refused(List.of(wh(1, "10:00", "10:00")), "Each period must start before it ends.");
        refused(List.of(wh(1, "14:00", "13:00")), "Each period must start before it ends.");
        refused(List.of(wh(1, "08:00", null)), "Each period must start before it ends.");
        refused(List.of(wh(1, "08:00", "12:00"), wh(1, "11:00", "14:00")),
                "Working periods on the same day must not overlap.");

        assertDoesNotThrow(() -> CatalogService.validateHours(List.of(wh(1, "08:00", "12:00"), wh(1, "12:00", "13:00"))),
                "touching periods are not an overlap");
        assertDoesNotThrow(() -> CatalogService.validateHours(List.of(wh(1, "08:00", "12:00"), wh(2, "08:00", "12:00"))),
                "same times on different days");
        assertDoesNotThrow(() -> CatalogService.validateHours(new ArrayList<>()), "empty week (day off everywhere)");
    }
}
