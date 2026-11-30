# Decisions and Reasoning

## 1. Technician visit

I would send the volunteer technician to **S06 – South Hills Fire Station** first.

The maintenance log says the battery was replaced on 24 March after a cloudy week. The logger was restarted, and the volunteer left after seeing the correct time on the screen. However, the checker identified 72 duplicate timestamp rows on 24 March, along with sudden changes in temperature and pressure around the same period.

My first check would be the logger clock and timestamp sequence. I would compare the logger time against a reliable UTC reference, inspect the duplicate records, and verify that the logger is recording at the expected 10-minute interval. I would then check the battery connection and logger restart history.

This is my first choice because a timing or restart problem can affect multiple channels, not just one sensor.

My second choice would be S05 – Eastside Rec Centre. Its humidity readings include 451 values outside the valid 0–100% range. The maintenance log also records a concern about humidity readings on 10 March. I would inspect the humidity sensor, its wiring and radiation shield, and compare it with a trusted reference instrument.

## 2. Least certain flag decision

I am least certain about the long flatline flags for rain and global horizontal irradiance (GHI).

The checker identifies long periods with repeated values. This can indicate a sensor or logger problem, but a flatline does not prove that the sensor failed. Rain can genuinely remain at zero during dry weather, and GHI can remain at zero during darkness.

I would not automatically exclude these periods. I would inspect the actual values, timestamps, daylight hours and nearby station readings. I would also check the sensor and maintenance history before making a final decision.

The missing information is direct sensor inspection, calibration records and independent observations for the flagged periods.

## 3. Examples of where AI can be wrong

- AI may interpret a long run of zero rain readings as a failed rain gauge. However, zero rainfall can be genuine during dry weather. The decision needs supporting evidence.
- AI may recommend excluding all weather data from a station because its GPS records have invalid navigation status. GPS problems affect confidence in location or clock information, but they do not automatically prove that every weather sensor is faulty.

These examples show why AI-generated flags need human review and supporting evidence.

## 4. What I would automate for 500 stations

I would automate basic checks such as missing records, duplicate timestamps, invalid physical ranges, unexpected logging intervals, long flatlines and sudden changes.

I would not automatically delete all flagged data. The system should create flags with evidence and recommended actions, while preserving the original readings.

I would require human review for ambiguous flatlines, calibration changes, maintenance events, GPS and clock issues, and decisions that could remove large amounts of data. I would also keep an audit trail of every correction or exclusion.

## 5. Estimated solar-noon time at S04

S04 is located at longitude 105.146° W.

A rough estimate using longitude gives solar noon near 19:01 UTC. Accounting approximately for the equation of time on 20 March 2025 gives an estimated time of **19:08 UTC**.

This is a manual estimate, not a direct measurement. It is useful as a sanity check when examining the timing of the GHI readings, but it should not be treated as an exact clock calibration.

