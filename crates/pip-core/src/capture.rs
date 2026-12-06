//! Crops and encodes a copied display in memory. Only a window the user saves reaches the library.
use image::codecs::jpeg::JpegEncoder;
use image::codecs::png::{CompressionType, FilterType, PngEncoder};
use image::imageops::{self, FilterType as Resize};
use image::{ExtendedColorType, ImageBuffer, ImageEncoder, Rgb};

/// A rectangle of a frame, in pixels.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Area {
    pub x: u32,
    pub y: u32,
    pub width: u32,
    pub height: u32,
}

impl Area {
    /// The pixels covered by a part given as fractions of the frame, clamped to it.
    /// A part under 8 pixels a side holds nothing to ask about, so it is refused.
    pub fn from_fractions(width: u32, height: u32, x: f64, y: f64, w: f64, h: f64) -> Option<Self> {
        if ![x, y, w, h].iter().all(|value| value.is_finite()) {
            return None;
        }
        // The small allowance keeps rounding noise, as in 0.6 * 50, from adding a pixel.
        let left = (x.max(0.0) * f64::from(width) + 1e-6).floor();
        let top = (y.max(0.0) * f64::from(height) + 1e-6).floor();
        let right = ((x + w).min(1.0) * f64::from(width) - 1e-6).ceil();
        let bottom = ((y + h).min(1.0) * f64::from(height) - 1e-6).ceil();
        if right - left < 8.0 || bottom - top < 8.0 {
            return None;
        }
        Some(Self {
            x: left as u32,
            y: top as u32,
            width: (right - left) as u32,
            height: (bottom - top) as u32,
        })
    }
}

fn opaque(rgba: &[u8]) -> Vec<u8> {
    rgba.chunks_exact(4)
        .flat_map(|pixel| [pixel[0], pixel[1], pixel[2]])
        .collect()
}

/// The RGBA pixels inside `area`. Empty if the area or the pixels don't fit the frame's size.
pub fn crop(width: u32, height: u32, rgba: &[u8], area: Area) -> Vec<u8> {
    let stride = width as usize * 4;
    if rgba.len() < stride * height as usize
        || u64::from(area.x) + u64::from(area.width) > u64::from(width)
        || u64::from(area.y) + u64::from(area.height) > u64::from(height)
    {
        return Vec::new();
    }
    let (left, length) = (area.x as usize * 4, area.width as usize * 4);
    let mut part = Vec::with_capacity(length * area.height as usize);
    for row in area.y as usize..(area.y + area.height) as usize {
        let start = row * stride + left;
        part.extend_from_slice(&rgba[start..start + length]);
    }
    part
}

/// A lossless copy for the library. Screens are opaque, so the alpha channel is dropped.
pub fn png(width: u32, height: u32, rgba: &[u8]) -> Vec<u8> {
    let mut encoded = Vec::new();
    let encoder =
        PngEncoder::new_with_quality(&mut encoded, CompressionType::Fast, FilterType::Adaptive);
    if encoder
        .write_image(&opaque(rgba), width, height, ExtendedColorType::Rgb8)
        .is_err()
    {
        return Vec::new();
    }
    encoded
}

/// A compact copy for display or for the local model, scaled so its longer side is at most `longest`.
pub fn jpeg(width: u32, height: u32, rgba: &[u8], longest: u32) -> Vec<u8> {
    let Some(rgb) = ImageBuffer::<Rgb<u8>, Vec<u8>>::from_raw(width, height, opaque(rgba)) else {
        return Vec::new();
    };
    let longer = width.max(height);
    let rgb = if longer > longest.max(1) {
        let scale = f64::from(longest.max(1)) / f64::from(longer);
        let size = |side: u32| ((f64::from(side) * scale).round() as u32).max(1);
        imageops::resize(&rgb, size(width), size(height), Resize::Triangle)
    } else {
        rgb
    };
    let mut encoded = Vec::new();
    if JpegEncoder::new_with_quality(&mut encoded, 88)
        .write_image(
            rgb.as_raw(),
            rgb.width(),
            rgb.height(),
            ExtendedColorType::Rgb8,
        )
        .is_err()
    {
        return Vec::new();
    }
    encoded
}

/// Characters file systems reject become spaces, and runs of space become one.
fn clean_name(name: &str) -> String {
    let cleaned: String = name
        .chars()
        .map(|c| {
            if c.is_control() || "<>:\"/\\|?*".contains(c) {
                ' '
            } else {
                c
            }
        })
        .collect();
    let joined = cleaned.split_whitespace().collect::<Vec<_>>().join(" ");
    let short: String = joined.chars().take(80).collect();
    short.trim_matches(|c| c == '.' || c == ' ').to_owned()
}

/// A file name made from a window's title.
pub(crate) fn window_file_name(title: &str) -> String {
    let name = clean_name(title);
    format!("{}.png", if name.is_empty() { "Window" } else { &name })
}

/// A pasted or dropped picture keeps its own name, without folders, and gets the extension of
/// what it actually contains.
pub(crate) fn picture_file_name(name: &str, extension: &str) -> String {
    let last = name.rsplit(['/', '\\']).next().unwrap_or_default();
    let stem = match last.rsplit_once('.') {
        Some((stem, _)) if !stem.trim().is_empty() => stem,
        _ => last,
    };
    let stem = clean_name(stem);
    format!(
        "{}.{extension}",
        if stem.is_empty() {
            "Pasted image"
        } else {
            &stem
        }
    )
}
