# Film grain in E-M1 Mark II picture modes

The [v1.6.0 D13 release notes](E125_v1.6.0_D13_README.md) describe a Grain setting with little or no visible effect in live view or saved JPEGs. We investigated whether the camera could use the grain seen in the Grainy Film I and II ART filters with other picture modes, including color recipes.

**We could pass a grain setting through part of the processing pipeline. We could not reliably add visible grain while preserving the selected picture mode and its colors.** The investigation is paused. The findings below concern experimental builds and in-camera JPEGs.

## Implementing the recipe Grain field

A recipe can carry a requested strength even when the camera produces no visible effect. Keep three observations separate when debugging a port.

| Boundary | How to check it | What a successful check establishes |
| --- | --- | --- |
| Recipe → bank | Read back the packed profile mask and compare it with the requested level. | The bank preserves the request. |
| Bank or menu → capture | Record the source byte and the destination byte for the same capture object. | The value reached the observed processing stage. |
| Capture → JPEG | Compare flat patches and a color target against the same picture mode with grain off. Verify the ART tags. | Whether the JPEG acquired texture while retaining its intended rendering. |

### Bank format and test vectors

We decoded an eight-profile QLU40.BIN bank and rebuilt it byte for byte with the same v4 bank tools. For this layout the header is 48 bytes, each profile occupies 5,200 bytes and the little-endian mask starts eight bytes into the profile. Check the format before using these offsets with another bank version.

~~~python
def read_grain(bank, index):
    if not 0 <= index < 8 or len(bank) < 48 + 5200 * (index + 1):
        raise ValueError("Invalid slot or incomplete profile")
    offset = 48 + 5200 * index + 8
    mask = int.from_bytes(bank[offset:offset + 4], "little")
    return (mask >> 30) & 3, bool(mask & 0x1000)
~~~

| Example from the test bank | Mask | Requested level | Compatibility bit 12 |
| --- | --- | ---: | --- |
| Other six profiles | `0x00000FFF` | 0 | Clear |
| Delta 100 | `0x40001FFF` | 1 | Set |
| HP5 | `0x80001FFF` | 2 | Set |
| Derived maximum test vector | `0xC0001FFF` | 3 | Set |

Preserve unrelated mask bits when editing recipes. Bit 12 was set in the two nonzero examples. We did not isolate its effect on the camera. The two high bits describe a request. A successful bank round trip says nothing about whether a particular capture consumed it.

### Firmware landmarks for tracing the request

Offsets below come from the decoded first block of the E125 D13-based investigation. Use the field names and surrounding instructions to relocate them in other builds. The UI address is a runtime address. The structure offsets use different bases.

| Location | Observation |
| --- | --- |
| `0x13FA97F` | Stock diagnostic reference to `ucMonochromeCreatorGranular` at source + `0x15AF`. |
| `0x140C1BA` | Stock diagnostic reference to `mode_monochrome_creator_granular` at capture settings + `0x5EAB`. |
| `0x3FD390`, `0x400220` | Native copy sites associated with internal mode `0x0C`. Check the mode before assuming the copy runs for a color recipe. |
| `0x4B2CA6` | D13 reads UI byte `0xA04DCA40` for levels 1–3 and writes object + `0x15D3`. With source at object + `0x24`, this is source + `0x15AF`. |
| `0x36F896`, `0x36F89A` | Copy from source + `0x15AF` to ISP parameter block + `0x724`. This is the last field where we verified the requested levels in Monochrome. |
| `0x4B3850`, `0x4B3874` | D13 accepts capture states `0x1000` or `0x30–0x3F` subject to additional conditions. State `0x0110` observed during separate JPEG noise-reduction work falls outside those checks. We did not establish that the same state applies to Color Wheel. |

The recipe mask, Color Wheel UI byte and experimental D1 switch are separate inputs. We have no end-to-end trace connecting a loaded recipe to grain generation in a color JPEG. In particular, forcing the destination byte in Monochrome tests whether that field is sufficient. It cannot validate the recipe loader.

## Does changing the setting reach image processing?

We compared the same target with grain disabled and at maximum strength. We used the middle gray patch to look for texture and used Grainy Film I as a positive control.

In Monochrome, the recorded parameter changed from 0 to 3 and retained its value until the observed routine returned. We saw a small change in fine texture, but no convincing film grain. Grainy Film I already showed pronounced grain with the experimental switch off. Switching it on produced no visible change there either.

This rules out a lost setting at the point we measured. We still do not know whether the JPEG processing stage reads that value or requires another operation to be enabled.

## Do Grainy Film I and II share a grain control?

We compared the two filters with Monochrome and other picture modes. Both Grainy Film variants reached a shared branch with distinct keys, `0x01010068` and `0x01020068`. We also recorded matches on repeated shots without changing profiles. Some matches occurred between logging windows, so the counters alone could not identify which call processed a given JPEG.

The shared routine at `0x3C12BB` makes no further calls. It sets bits 2 and 20 and clears bits 4 and 5 in the control word at offset `+0x44`. The return path jumps from `0x3C14BD` to `0x3C54B5`, skipping a candidate bit 20 check at `0x3C2556`. That check therefore cannot explain grain along this path. Addresses refer to the first decoded firmware block of the experimental builds.

In 112 paired simulations with synthetic inputs, both variants produced identical control-word writes and identical data in the output blocks we examined. The camera JPEGs differed visibly in texture. The simulations covered only part of the pipeline, so the difference could arise outside the observed routines.

## Could the tone curve explain the texture?

We tried replacing the Grainy Film I tone curve with a linear curve. The emulator confirmed that the modified routine wrote a linear table. The camera still produced strong texture. We could not confirm whether it used that table when saving the JPEG.

| Picture mode and test condition | Midtone texture measurement |
| --- | ---: |
| Monochrome | 1.20 |
| Grainy Film II | 52.65 |
| Grainy Film I, linear curve experiment | 76.01 |
| Grainy Film I, reference | 77.25–77.45 |

We measured the standard deviation of horizontal differences between neighboring pixels in flat midtone patches and took the median across patches. Higher values indicate larger local brightness changes. Framing and JPEG quantization varied, so these numbers cannot establish grain strength or isolate the effect of the curve.

## Can we reuse the shared routine in another picture mode?

We tried invoking the shared routine from Monochrome and Natural. Some processing jobs bypassed the experimental switch. In one camera series, neither mode showed visible grain. In a later series, both switch-on JPEGs were entirely black and white and carried the same ART metadata as the Grainy Film II reference. The Super Control Panel sometimes continued to show Grainy Film after the switch was turned off.

The operator had selected Natural for part of the series. The JPEGs alone could not confirm the starting mode. Both switch-on diagnostic records contained only `FF` bytes, so we could not verify the extra call for those exposures. The observed behavior is consistent with a broader filter change. It does not establish that the shared routine alone caused the change.

For anyone comparing camera JPEGs, Olympus `ArtFilter` (`0x0529`) reported 6 for both variants. Check `ArtFilterEffect` (`0x052F`) as well. Its first value was 6 for Grainy Film I and 19 for Grainy Film II. See the [Olympus MakerNote reference](https://exiftool.sourceforge.net/TagNames/Olympus.html).

## How to avoid false positives when tracing ART processing

- At `0x3CC7FC`, the two Grainy Film keys reached the comparison in emulation with state `0x1000` and subtype `0x101`. A later comparison could overwrite the previous hit before the JPEG was saved. Clearing only the counter left stale keys. Keep separate records for comparisons, matches and returns, each with a sequence number and object address.
- At `0x3C14B7`, count returns from this specific call site. Save the key before the call because the callee overwrites D0. Capture the control word immediately after return. Starting at zero, one observed sequence was `0x4 → 0x100004 → 0x100006`. A matching word can also result from another caller.
- The experimental redirect checked keys 2 through 5 and required a switch byte of exactly 1. Emulating that branch in isolation missed jobs that never reached it. Log job selection before attributing a missing call to the switch.
- The curve selector at `0x3CBDC6` pointed to the same curves as `0x3B85E8`. The five selector pairs at `0x3CC5E1` copy a value from `+0x1599` to `+0x298` and appear to concern monochrome toning. The menu mapping remains unverified. Neither observation establishes a grain intensity control.

### Suggested capture protocol

Use a fixed camera, manual exposure, fixed low ISO, fixed white balance, constant lighting and identical JPEG settings. Include a smooth gray patch and saturated colors in the same frame. Keep the camera powered on and take two frames per state in an off → on → off sequence for each mode. Record the selected mode before each exposure. Include Grainy Film I and II with the experimental switch off as references. For a recipe test, use identical profiles differing only in the grain request and record the active slot and decoded mask.

Use the first frame as a counter baseline. Match the job address at the switch, at return and at the JPEG boundary. Reject stale records and all-ones diagnostics. Preview processing can advance global counters between frames. If logging through EXIF UserComment, reserve an empty field and disable any competing recipe-name writer for that run. Check the saved JPEG independently of the display.

## What remains open

The tests leave open whether the camera can generate grain independently of the ART filter. The most useful next comparison would trace the image operations scheduled for Grainy Film I and II, Monochrome and another ART filter. A control run with logging enabled and the experimental redirect disabled would first help determine why the diagnostic records were lost.

For recipe authors, the available evidence does not support treating the Grain value as a reliable strength control for color JPEGs.
