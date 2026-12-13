# Zone pair motion in Chromium, December 12, 2026 (Central)

[AC-009-04](../specs/009-zone-pairs.md#14-acceptance-tests) passed with synthetic inputs.
This check exercised the widget's canvas independently of session collection and rate
estimation. It makes no claim about device performance.

## Method

With Playwright 1.62.0 and headless Chromium 140.0.7339.0 on Linux, load the branch fixture
on the loopback development server and import the [widget](../../src/jwicket/static/js/widgets/zonepairs.js)
and DOM helper from the served modules. Mount a ZonePairs instance with root scope,
valid inventory and one visible trust to untrust row. Set the sample's rates map for that
row, call stop before each independent case to empty both lanes, then render the selected pair.
Use 12 Mbps on both wings. Count canvas fillRect calls for the first lane as paints,
record rectangle heights and count arc calls by lane. Count only the widget's canvas.
Arc counts include redraws of existing pulses. The [unit tests](../../tests/js/zonepairs.test.mjs)
check the emission function and synthetic clocks separately.

## Results

| Input | Observation |
| --- | --- |
| 1,000 and 16,000 pps for 2.6 s | Both bands were 8.401 CSS pixels thick. In 155 paints the lanes drew 319 and 1,459 arcs. |
| 36,000 and 100,000 pps for 2.6 s | Same width. Both lanes drew 2,245 arcs over 157 paints at the 12 pulses/s cap. |
| Zero pps | One static paint and no arcs over 800 ms. |
| 350 ms sample lifetime at 36,000 pps | The canvas disappeared. Paint count stayed at 22 between 750 and 1,050 ms. |
| Idle view | No canvas or paints over 800 ms. |
| Switch reduced motion on during animation | One static repaint. The count held at 165 arcs per lane over two observations 500 ms apart. Restoring motion resumed drawing. |
| Destroy the widget | Paint count stayed at 88 after 500 ms. |

No console error, page exception or CSP violation appeared. The teardown observation alone
does not establish AC-009-06. Network equivalence, frame cost and routing-engine work remain open.
