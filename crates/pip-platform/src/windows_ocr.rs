//! Windows text recognition for saved screenshots, in this process and from memory.
use windows::Graphics::Imaging::{BitmapAlphaMode, BitmapDecoder, BitmapPixelFormat};
use windows::Media::Ocr::OcrEngine;
use windows::Storage::Streams::{DataWriter, InMemoryRandomAccessStream};

pub fn read(image: &[u8]) -> Result<String, String> {
    let engine = OcrEngine::TryCreateFromUserProfileLanguages().map_err(|_| {
        "Install a Windows OCR language to search the words in screenshots.".to_owned()
    })?;
    // An image Windows can't decode has no words to find, so it counts as read.
    Ok(recognize(&engine, image).unwrap_or_default())
}

fn recognize(engine: &OcrEngine, image: &[u8]) -> windows::core::Result<String> {
    let stream = InMemoryRandomAccessStream::new()?;
    let writer = DataWriter::CreateDataWriter(&stream)?;
    writer.WriteBytes(image)?;
    writer.StoreAsync()?.join()?;
    // Detaching keeps the stream open when the writer is released.
    writer.DetachStream()?;
    stream.Seek(0)?;
    let decoder = BitmapDecoder::CreateAsync(&stream)?.join()?;
    let limit = OcrEngine::MaxImageDimension()?;
    if decoder.PixelWidth()? > limit || decoder.PixelHeight()? > limit {
        return Ok(String::new());
    }
    let bitmap = decoder
        .GetSoftwareBitmapConvertedAsync(BitmapPixelFormat::Bgra8, BitmapAlphaMode::Premultiplied)?
        .join()?;
    Ok(engine.RecognizeAsync(&bitmap)?.join()?.Text()?.to_string())
}
