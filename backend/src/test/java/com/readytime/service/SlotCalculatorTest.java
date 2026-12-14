package com.readytime.service;

import com.readytime.model.Appointment;
import com.readytime.model.AppointmentStatus;
import com.readytime.model.WorkingHour;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.LocalTime;
import java.util.List;

import static org.junit.jupiter.api.Assertions.*;

/** UT-01 to UT-08: slot calculation (testing plan section 4.3). */
class SlotCalculatorTest {

    // Monday 14 December 2026, so day 1 periods apply
    static final LocalDate MONDAY = LocalDate.of(2026, 12, 14);
    static final LocalDate TUESDAY = MONDAY.plusDays(1);
    static final LocalDate SUNDAY = LocalDate.of(2026, 12, 20);

    static WorkingHour wh(int day, String from, String to) {
        return new WorkingHour(day, LocalTime.parse(from), LocalTime.parse(to));
    }

    static LocalDateTime at(LocalDate d, String time) {
        return d.atTime(LocalTime.parse(time));
    }

    /** Seeded demo week: Mon-Fri 08:00-12:00 and 13:00-17:00, Sat 09:00-13:00. */
    static List<WorkingHour> demoWeek() {
        return List.of(
                wh(1, "08:00", "12:00"), wh(1, "13:00", "17:00"),
                wh(2, "08:00", "12:00"), wh(2, "13:00", "17:00"),
                wh(3, "08:00", "12:00"), wh(3, "13:00", "17:00"),
                wh(4, "08:00", "12:00"), wh(4, "13:00", "17:00"),
                wh(5, "08:00", "12:00"), wh(5, "13:00", "17:00"),
                wh(6, "09:00", "13:00"));
    }

    @Test
    @DisplayName("UT-01 allSlots: 09:00-12:00 with a 45 min service gives 09:00, 09:45, 10:30, 11:15 only")
    void ut01_slotsStepByDuration() {
        List<LocalDateTime> slots = SlotCalculator.allSlots(List.of(wh(1, "09:00", "12:00")), MONDAY, 45);
        assertEquals(List.of(at(MONDAY, "09:00"), at(MONDAY, "09:45"), at(MONDAY, "10:30"), at(MONDAY, "11:15")), slots);
    }

    @Test
    @DisplayName("UT-02 allSlots: Sunday with only Mon-Sat periods gives an empty list")
    void ut02_dayWithoutPeriods() {
        assertTrue(SlotCalculator.allSlots(demoWeek(), SUNDAY, 30).isEmpty());
    }

    @Test
    @DisplayName("UT-03 allSlots: period shorter than the service gives nothing, equal length gives one slot")
    void ut03_periodLengthBoundary() {
        assertTrue(SlotCalculator.allSlots(List.of(wh(1, "09:00", "09:20")), MONDAY, 30).isEmpty(), "(a) 20 min period");
        assertEquals(List.of(at(MONDAY, "09:00")),
                SlotCalculator.allSlots(List.of(wh(1, "09:00", "09:30")), MONDAY, 30), "(b) 30 min period");
    }

    @Test
    @DisplayName("UT-04 allSlots: periods given out of order come back sorted, nothing at 12:00 (break)")
    void ut04_unorderedPeriodsSorted() {
        List<LocalDateTime> slots = SlotCalculator.allSlots(
                List.of(wh(1, "13:00", "17:00"), wh(1, "08:00", "12:00")), MONDAY, 60);
        assertEquals(8, slots.size());
        assertEquals(List.of(at(MONDAY, "08:00"), at(MONDAY, "09:00"), at(MONDAY, "10:00"), at(MONDAY, "11:00"),
                at(MONDAY, "13:00"), at(MONDAY, "14:00"), at(MONDAY, "15:00"), at(MONDAY, "16:00")), slots);
        assertFalse(slots.contains(at(MONDAY, "12:00")));
    }

    @Test
    @DisplayName("UT-05 freeSlots: now = 10:00 on the same day, first free slot is 10:30 (A4)")
    void ut05_pastSlotsRemoved() {
        List<LocalDateTime> free = SlotCalculator.freeSlots(List.of(wh(1, "08:00", "12:00")), MONDAY, 30,
                List.of(), at(MONDAY, "10:00"));
        assertEquals(List.of(at(MONDAY, "10:30"), at(MONDAY, "11:00"), at(MONDAY, "11:30")), free);
        assertFalse(free.contains(at(MONDAY, "10:00")), "a slot starting exactly now is not free");
    }

    @Test
    @DisplayName("UT-06 freeSlots: booking 10:00-10:30 removes 10:00 only, touching slots stay")
    void ut06_bookedSlotRemoved() {
        Appointment booked = new Appointment(1, 10, "Client", 20, "Provider", 5, "Consultation",
                at(TUESDAY, "10:00"), at(TUESDAY, "10:30"), AppointmentStatus.BOOKED);
        List<LocalDateTime> free = SlotCalculator.freeSlots(List.of(wh(2, "08:00", "12:00")), TUESDAY, 30,
                List.of(booked), at(MONDAY, "10:00"));
        assertFalse(free.contains(at(TUESDAY, "10:00")));
        assertTrue(free.contains(at(TUESDAY, "09:30")));
        assertTrue(free.contains(at(TUESDAY, "10:30")));
        assertEquals(7, free.size());
    }

    @Test
    @DisplayName("UT-07 overlaps: 09:00-10:00 against 10:00-11:00, 09:30-10:30, 09:15-09:45, 08:00-09:00")
    void ut07_overlaps() {
        LocalDateTime s = at(MONDAY, "09:00"), e = at(MONDAY, "10:00");
        assertFalse(SlotCalculator.overlaps(s, e, at(MONDAY, "10:00"), at(MONDAY, "11:00")), "touching after");
        assertTrue(SlotCalculator.overlaps(s, e, at(MONDAY, "09:30"), at(MONDAY, "10:30")), "partial");
        assertTrue(SlotCalculator.overlaps(s, e, at(MONDAY, "09:15"), at(MONDAY, "09:45")), "inside");
        assertFalse(SlotCalculator.overlaps(s, e, at(MONDAY, "08:00"), at(MONDAY, "09:00")), "touching before");
    }

    @Test
    @DisplayName("UT-08 isInsideWorkingHours: inside, past period end, across midnight, over the break, wrong weekday")
    void ut08_insideWorkingHours() {
        List<WorkingHour> hours = demoWeek();
        assertTrue(SlotCalculator.isInsideWorkingHours(hours, at(MONDAY, "09:00"), at(MONDAY, "10:00")));
        assertFalse(SlotCalculator.isInsideWorkingHours(hours, at(MONDAY, "16:30"), at(MONDAY, "17:30")));
        assertFalse(SlotCalculator.isInsideWorkingHours(List.of(wh(1, "08:00", "23:59")),
                at(MONDAY, "23:30"), at(TUESDAY, "00:30")));
        assertFalse(SlotCalculator.isInsideWorkingHours(hours, at(MONDAY, "11:30"), at(MONDAY, "12:30")));
        assertFalse(SlotCalculator.isInsideWorkingHours(hours, at(SUNDAY, "09:00"), at(SUNDAY, "10:00")));
    }
}
