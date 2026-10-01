// flybox.scad — a parametric, printable fly box.
// BUS 3221 Sept 17 class build: "an editable, code-generated physical-product model."
// Andrew Swann. Every dimension below is a parameter; change one, press F5, the part updates.
//
// Render:   openscad -o flybox_base.stl -D 'part="base"' flybox.scad
//           openscad -o flybox_lid.stl  -D 'part="lid"'  flybox.scad
//           openscad -o flybox.png      -D 'part="assembly"' --autocenter --viewall flybox.scad
// Units: millimetres.

// ---------- what to render ----------
part = "assembly";     // "base" | "lid" | "assembly" | "open"

// ---------- size of the pocket you want ----------
inner_len   = 100;     // long side of the fly compartment
inner_wid   = 60;      // short side
inner_depth = 22;      // floor of rib bed to underside of lid — deep enough for a #10 hopper

// ---------- printing ----------
wall        = 2.0;     // side wall thickness (>= 2 perimeters at 0.4 mm nozzle)
floor_t     = 1.6;     // floor thickness
corner_r    = 4;       // outside corner radius
clearance   = 0.25;    // gap per side between lid skirt and base wall (tune for your printer)

// ---------- the rib bed that holds the hooks ----------
rib_count   = 5;       // number of rib rows running the long way
rib_h       = 8;       // rib height above the floor
rib_w       = 3.2;     // rib thickness
slit_w      = 0.8;     // slit cut down the crown of each rib — hook shank pinches in here
slit_depth  = 5;       // how far the slit goes down into the rib
rib_margin  = 6;       // gap from the wall to the first rib

// ---------- lid ----------
lid_t       = 1.6;     // lid top thickness
skirt_h     = 8;       // how far the lid skirt drops over the base
lip_h       = 1.0;     // bump height of the snap lip inside the skirt (0 = no snap)

// ---------- derived (do not edit) ----------
outer_len = inner_len + 2*wall;
outer_wid = inner_wid + 2*wall;
base_h    = floor_t + inner_depth;
rib_pitch = (inner_wid - 2*rib_margin) / (rib_count - 1);
eps       = 0.01;      // overlap so unioned parts share volume, not just a face (see build note)
$fn = 48;

// Rounded-rectangle prism, centred in x/y, sitting on z=0.
module rrect(l, w, h, r) {
    linear_extrude(h)
        offset(r = r) offset(delta = -r)
            square([l, w], center = true);
}

module base() {
    difference() {
        rrect(outer_len, outer_wid, base_h, corner_r);
        // hollow the pocket
        translate([0, 0, floor_t])
            rrect(inner_len, inner_wid, base_h, max(corner_r - wall, 0.5));
    }
    // rib bed
    for (i = [0 : rib_count - 1]) {
        y = -inner_wid/2 + rib_margin + i * rib_pitch;
        translate([0, y, floor_t - eps])
            difference() {
                translate([-inner_len/2 + 1, -rib_w/2, 0])
                    cube([inner_len - 2, rib_w, rib_h + eps]);
                // the slit that pinches the hook
                translate([-inner_len/2, -slit_w/2, rib_h + eps - slit_depth])
                    cube([inner_len, slit_w, slit_depth + 1]);
            }
    }
}

module lid() {
    skirt_in_l = outer_len + 2*clearance;
    skirt_in_w = outer_wid + 2*clearance;
    skirt_out_l = skirt_in_l + 2*wall;
    skirt_out_w = skirt_in_w + 2*wall;
    difference() {
        rrect(skirt_out_l, skirt_out_w, lid_t + skirt_h, corner_r + wall);
        translate([0, 0, lid_t])
            rrect(skirt_in_l, skirt_in_w, skirt_h + 1, corner_r);
    }
    // snap lip: a small ridge near the bottom of the skirt on the two long sides
    if (lip_h > 0)
        for (s = [-1, 1])
            translate([-skirt_in_l/2 + corner_r*2, s*(skirt_in_w/2) - (s > 0 ? lip_h : eps), lid_t + skirt_h - 2])
                cube([skirt_in_l - corner_r*4, lip_h + eps, 1.2]);
}

if (part == "base") base();
if (part == "lid") lid();
if (part == "assembly") {
    base();
    // lid closed: flipped and dropped over the base
    translate([0, 0, base_h + lid_t]) mirror([0, 0, 1]) lid();
}
if (part == "open") {
    base();
    translate([0, outer_wid + 20, 0]) lid();
}
