"""Generate the Pip K150 desk shell in millimetres with CadQuery 2.6.1."""
from pathlib import Path
import cadquery as cq
import trimesh

OUT = Path(__file__).resolve().parent
LENGTH, WIDTH, CASE_DEPTH = 48.0, 24.0, 14.0  # the front key adds another 1 mm
SIDE_GAP = 0.40
SEAT = 2.4
ENDPLAY = 0.60
BACK = SEAT + CASE_DEPTH + ENDPLAY
PLATE_THICK = 2.4
TRACK_GAP = 0.30
DEPTH = 21.8
WINDOW_X, BUTTON_X = -6.8, 13.5


def rounded(w, h, r, z, depth, x=0, y=0):
    return (cq.Workplane("XY", origin=(x, y, z)).sketch().rect(w, h)
            .vertices().fillet(r).finalize().extrude(depth))


def block(x1, x2, y1, y2, z1, z2):
    return (cq.Workplane("XY").box(x2-x1, y2-y1, z2-z1, centered=False)
            .translate((x1, y1, z1)))


def tie_hole():
    return cq.Workplane("XY", origin=(26.4, 6.5, -1)).circle(1.35).extrude(DEPTH+2)


def make_shell():
    shell = rounded(59, 34, 8, 0, DEPTH)
    # Two coplanar soles give the display a landscape desk orientation.
    for x in (-16, 16):
        shell = shell.union(rounded(16, 10, 3.5, 0, DEPTH, x, -15))
    shell = shell.edges("<Z").fillet(1.8).edges(">Z").fillet(0.8)
    pocket = rounded(LENGTH+2*SIDE_GAP, WIDTH+2*SIDE_GAP, 3+SIDE_GAP,
                     SEAT, DEPTH)
    shell = shell.cut(pocket)
    shell = shell.cut(rounded(29.0, 18.8, 2.8, -1, SEAT+2, WINDOW_X))
    shell = shell.cut(rounded(9.0, 17.0, 4.2, -1, SEAT+2, BUTTON_X))
    # Leave broad service openings for a finger, sound and USB plug overmould.
    for a, b in ((-22, -11.9), (11.9, 22)):
        relief = block(-21.8, 21.8, a, b, SEAT+1.2, BACK-1.15).edges("|Y").fillet(1.5)
        shell = shell.cut(relief)
    for a, b in ((-32, -23.8), (23.8, 32)):
        relief = block(a, b, -10.3, 10.3, SEAT+0.65, BACK-0.55).edges("|X").fillet(1.5)
        shell = shell.cut(relief)
    # The keeper enters from +X. Its opposite end stops against the closed wall.
    track = block(-25.4, 32, -14.45, 14.45, BACK-TRACK_GAP, BACK+PLATE_THICK+TRACK_GAP)
    shell = shell.cut(track)
    # Open the end of the track so its thumb tab is accessible at the rear.
    shell = shell.cut(block(24, 32, -9, 9, BACK, DEPTH+1))
    return shell.cut(tie_hole())


def make_keeper():
    plate = rounded(49.4, 28.2, 2.6, BACK, PLATE_THICK, -0.6)
    grip = rounded(8.5, 16.0, 2.2, BACK, PLATE_THICK, 24.4)
    return plate.union(grip).cut(tie_hole())


def make_gauge():
    # The USB end slides through. The relief clears the raised face key.
    gauge = block(-3, 3, -15, 15, 0, BACK+2.2)
    gap = WIDTH/2+SIDE_GAP
    gauge = gauge.cut(block(-4, 4, -gap, gap, SEAT, BACK))
    gauge = gauge.cut(block(-4, 4, -9.5, 9.5, -1, SEAT+0.1))
    # Print standing on the section face. No bridge crosses the channel.
    return gauge.rotate((0, 0, 0), (0, 1, 0), 90).translate((0, 0, 3))


def check_models(shell, plate, gauge):
    for shape in (shell, plate, gauge):
        assert len(shape.solids().vals()) == 1 and shape.val().isValid()
    device = rounded(LENGTH, WIDTH, 3, SEAT, CASE_DEPTH)
    device = device.union(rounded(3.2, 12.2, 1.4, SEAT-1, 1.1, BUTTON_X))
    for height in (0, 1, 4, 10, 16, 22):
        assert shell.intersect(device.translate((0, 0, height))).val().Volume() < 1e-5
    assert device.intersect(plate).val().Volume() < 1e-5
    for shift in range(60):
        assert shell.intersect(plate.translate((shift, 0, 0))).val().Volume() < 1e-5


if __name__ == "__main__":
    shell, keeper, gauge = make_shell(), make_keeper(), make_gauge()
    check_models(shell, keeper, gauge)
    for name, print_shape in (("desk-shell", shell), ("back-keeper", keeper.translate((0, 0, -BACK))),
                              ("fit-gauge", gauge)):
        path = OUT/(name+".stl")
        cq.exporters.export(print_shape, str(path), tolerance=0.035, angularTolerance=0.12)
        mesh = trimesh.load_mesh(path)
        # Fillet seams can tessellate to repeated vertices in 32-bit binary STL.
        mesh.update_faces(mesh.nondegenerate_faces(height=1e-8))
        mesh.remove_unreferenced_vertices()
        mesh.export(path)
        printed = trimesh.load_mesh(path)
        assert printed.is_volume and len(printed.split(only_watertight=False)) == 1
        assert abs(printed.bounds[0][2]) < 1e-5
    assembly = cq.Assembly().add(shell, name="Shell").add(keeper, name="Keeper")
    cq.exporters.export(assembly.toCompound(), str(OUT/"pip-body.step"))
