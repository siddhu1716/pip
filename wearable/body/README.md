# Pip's first StickS3 body

This printable desk shell takes the **complete M5Stack StickS3 K150 in its factory housing**. A wide front opening exposes the landscape LCD. The smaller opening gives a fingertip access to button A. Two short feet support the shell on the desk. The keeper slides across the back after the device is seated.

![CAD preview with the manufacturer’s StickS3 case and Pip's actual eye artwork](assembled-preview.png)

## Files for Robu

| Order | File | Size in mm | Purpose |
| --- | --- | --- | --- |
| 1 | [Fit gauge](fit-gauge.stl) | 19.2 × 30 × 6 | Checks the board width and depth against the proposed allowances. Slide it on from a short end with the key facing the split lip. |
| 2 | [Desk shell](desk-shell.stl) | 59 × 37 × 21.8 | One piece, visor face down as exported. Feet face down when used on the desk. |
| 2 | [Back keeper](back-keeper.stl) | 53.95 × 28.2 × 2.4 | One piece, printed flat. Both parts in order 2 are needed for the assembly. |

For the first quote select one fit gauge, millimetres and 100% scale. Single-colour FDM in PLA is suitable for a desk fit test if offered. Robu accepts STL and STEP and calculates price from the file and selected options. Their service can plan supports for the shell's side windows. Keep the rear slide channels clear of support residue. [Robu printing service](https://robu.in/product/3d-printing-service1/) · [File and process guide](https://robu.in/3d-printing-guide/)

## Fit and assembly

1. Test the bare K150 with your USB data cable. Check the eyes, both buttons and a gentle shake before fitting the body.
2. Try the printed gauge from the end of the unpowered K150. It should slide with light finger pressure, clear the raised key and come back off easily. A tight result calls for increasing the corresponding clearance in the model before ordering the shell.
3. Set the shell visor down. Lower the K150 from the back, lining up its screen and front button with the openings. Slide the keeper in from the tab side until its small hole lines up with the one in the shell. Pull the keeper out to remove the K150.
4. With the shell standing on its feet, insert your own USB plug. Check that the cable seats fully, both buttons click freely, the microphone picks up speech and the speaker sounds clear. The gauge only tests the housing cross-section.
5. For a later wearable trial, a cord loop through **both** aligned holes can secure the sliding keeper. The flat rear face can take the badge backing once you have checked its actual size and balance. Test retention over a soft surface before wearing. Place the NFC sticker on a separate plastic surface and check iPhone reads before attaching it permanently.

## Geometry and verification

The stock body is 48 × 24 × 14 mm plus the 1 mm front key. The pocket has 0.40 mm clearance per side and 0.60 mm behind the case. The nominal keeper track allows 0.35 mm per side and 0.30 mm above and below the plate. These are first-print allowances. Printer variation, plug overmould, button feel, acoustics and clothing retention need a physical test. [M5Stack mechanical drawing](https://m5stack-doc.oss-cn-shenzhen.aliyuncs.com/1207/K150-sticks3.pdf) · [Manufacturer's structure file](https://github.com/m5stack/M5_Hardware/tree/master/Products/K150_StickS3/Structures)

All three STLs were checked for closed surfaces, consistent winding and one connected solid each. The printable shell was checked against the nominal board insertion path and the keeper slide path. The assembled-case portion of M5Stack's STL was also sampled at vertices and triangle centres. The case touches the front seat and has 0.60 mm of nominal rear clearance. The render shows that digital assembly.

Edit the [STEP model](pip-body.step) in CAD or change the dimensions in [model.py](model.py). To regenerate the STLs and STEP, install CadQuery 2.6.1 and trimesh 5.2.2 in a separate Python environment and run `python wearable/body/model.py` from the repository root.
