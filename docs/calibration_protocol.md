# Seat-range calibration: method and results

**Why this test is needed.** The radar can see people up to about 6 m away. In a library there are
other people close by: someone at the seat behind, people walking in the aisle, and someone at the
next seat. The system must count only the person sitting at *this* seat. It does this with a seat
range: radar targets further away than `SEAT_RANGE_CM` (in `firmware/seat_node/seat_node.ino`) are
ignored. This test measures real distances to choose that range.

**Result in short.** A range of 150 cm counts the seated user in every normal posture and ignores
the seat behind, the aisle and the neighbouring seat. The full results are in section 4.

The test can be run at any desk that is set up with library-like distances. Only the distances
matter, not the room. It was run once with the final firmware. The measured values are filled in
below, so the test can be repeated and compared.

## 1. Set-up: distances to measure first

All distances are measured horizontally from the centre of the front of the radar.

| # | What | Typical library value | Measured at the test desk |
|---|---|---|---|
| G1 | Height of the radar above the floor | — | 70 cm |
| G2 | Direction the radar faces | level, towards the chair | level, towards the chair |
| G3 | Desk depth | ~80 cm | set up as ~80 cm (a real library desk was not measured) |
| G4 | Radar → front edge of the chair seat (chair pushed in) | — | 52 cm |
| G5 | Radar → chair back | — | 56 cm |
| G6 | Radar → chest of a person sitting normally | ~60 cm | 62 cm |
| G7 | Radar → **mark A**, the seat behind (people sitting back to back) | ~200 cm | 200 cm |
| G8 | **Aisle**: the space between the chair back and mark A | ~100–200 cm | — |
| G9 | **Mark C**, the neighbouring seat, 60 cm to the side of the chair | ~85 cm from the radar | 60 cm to the side (≈ 86 cm from the radar) |

Mark A and mark C are taped on the floor. The radar is not moved after these distances are measured.

## 2. Test steps (1 minute each, in this order)

At the start of each step, press the matching button on the phone page. This records what was
really happening (the ground truth). Pressing the same button again starts a new period, so steps
with the same button stay separate in the data.

| Step | Situation | Button | Correct system output |
|---|---|---|---|
| 1 | Seat empty, nobody in the room | ABSENT | ABSENT |
| 2 | Sitting still, reading | PRESENT | PRESENT |
| 3 | Sitting, typing or writing (upper body moving) | PRESENT (again) | PRESENT |
| 3b | Sitting, leaning far back in the chair | PRESENT (again) | PRESENT |
| 4 | Seat empty, a person sitting still at mark A (seat behind, 200 cm) | BEHIND | ABSENT |
| 5 | Seat empty, a person walking slowly up and down the aisle | BEHIND (again) | ABSENT |
| 6 | Seat empty, a person sitting still at mark C (next seat) | BEHIND (again) | ABSENT |
| 7 | Seat empty, a bag on the chair, nobody in the room | OBJECT | ABSENT (the system cannot sense bags) |
| — | End of the test | END | — |

During the test, the lights are not changed and nobody else is in the room.

## 3. How the results are worked out

`python server/analyse.py` matches each button period with the radar data. The first 20 s of each
step are left out, because the person is still moving into position. For each step, two numbers
are reported:

- **Nearest target distance:** the distance of the closest person the radar sees. The range shown
  goes from the 5th to the 95th percentile of the 5-second reports, which leaves out the most
  extreme 5 % at each end.
- **In range:** the share of 5-second reports in which most radar readings had a person inside the
  seat range.

How the seat range is chosen:

- Put the range halfway between the furthest normal seated distance (95th percentile) and the
  closest distance of the nearest other person (5th percentile), as long as the two do not overlap.
- If the neighbour (step 6) overlaps with the seated distances, distance alone cannot tell them
  apart. In that case, narrow the radar's view to the sides (for example with aluminium foil
  shields, or by moving the radar further under the desk), then repeat steps 2, 3 and 6.
- After changing `SEAT_RANGE_CM`, repeat steps 2–6 once to check.

## 4. Results with a 150 cm seat range

| Step | Situation | Nearest target (5th–95th percentile) | In range | Seat shown as |
|---|---|---|---|---|
| 1 | Seat empty | 222–232 cm | 0 % | empty (after the 20 s wait) |
| 2 | Sitting still | 52–85 cm | 100 % | occupied |
| 3 | Sitting, typing | 37–53 cm | 100 % | occupied |
| 3b | Sitting, leaning back | 133–198 cm | 70 % | occupied the whole time (the 20 s wait covers the short gaps) |
| 4 | Person at mark A (seat behind) | 211–245 cm | 0 % | empty |
| 5 | Person walking in the aisle | 185–219 cm | 0 % | empty |
| 6 | Person at mark C (next seat) | 124–294 cm | 8 % | empty |
| 7 | Bag on the empty chair | 377–457 cm | 0 % | empty (bags are not sensed) |

**Check of the radar distance.** For a person sitting still, the radar's median distance was 62 cm,
the same as the chest distance measured with a tape (G6).

**What the results mean:**

- Sitting normally and working are always inside the 150 cm range, so the seat is always shown as
  occupied.
- The seat behind, the aisle and the next seat are always shown as empty. The next seat was inside
  the range in only 8 % of reports, too few to change the state.
- Leaning far back is the only overlap. The user is then up to 198 cm away, and the seat behind
  starts at 211 cm. Even so, the seat stayed occupied, because the 20 s wait bridges the short
  moments when the user is out of range.

**Decision: keep 150 cm.** A 200 cm range would cover all of the leaning-back position, but would
leave only about 13 cm between this seat and the seat behind. The narrower range plus the 20 s
wait is safer.

**Known limits:**

- Leaning very far back stays close to the edge of the range.
- If the seat is empty and someone stands right next to the desk, they can still be counted.
