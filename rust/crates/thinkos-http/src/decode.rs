//! Content encodings as httpx undoes them: whatever the server names, asked for or not.

use std::io::{self, Write};

use brotli_decompressor::DecompressorWriter;
use bytes::Bytes;
use flate2::write::{DeflateDecoder, GzDecoder, ZlibDecoder};
use hyper::HeaderMap;
use hyper::header::CONTENT_ENCODING;

use crate::Problem;

const BROTLI_BUFFER: usize = 16 * 1024;
/// More than this out of one piece of an answer is an attack, not a compression.
const MOST_AT_ONCE: usize = 64 * 1024 * 1024;

#[derive(Default)]
struct Output(Vec<u8>);

impl Write for Output {
    fn write(&mut self, piece: &[u8]) -> io::Result<usize> {
        if self.0.len() + piece.len() > MOST_AT_ONCE {
            return Err(io::Error::other("the answer unpacks to too much"));
        }
        self.0.extend_from_slice(piece);
        Ok(piece.len())
    }

    fn flush(&mut self) -> io::Result<()> {
        Ok(())
    }
}

enum Step {
    Gzip(GzDecoder<Output>),
    /// Servers mean zlib or bare deflate by it: the first bytes tell.
    Deflate(Vec<u8>),
    Zlib(ZlibDecoder<Output>),
    Bare(DeflateDecoder<Output>),
    Brotli(Box<DecompressorWriter<Output>>),
    /// The packed part is over. Anything behind it is passed over, as httpx does.
    Over,
}

/// The steps in the order they have to be undone.
#[derive(Default)]
pub struct Decoder(Vec<Step>);

impl Decoder {
    pub fn of(headers: &HeaderMap) -> Self {
        let names = headers
            .get_all(CONTENT_ENCODING)
            .iter()
            .filter_map(|value| value.to_str().ok())
            .flat_map(|value| value.split(','));
        let mut steps: Vec<_> = names
            .filter_map(|name| match name.trim().to_ascii_lowercase().as_str() {
                "gzip" => Some(Step::Gzip(GzDecoder::new(Output::default()))),
                "deflate" => Some(Step::Deflate(Vec::new())),
                "br" => Some(Step::Brotli(Box::new(DecompressorWriter::new(
                    Output::default(),
                    BROTLI_BUFFER,
                )))),
                _ => None,
            })
            .collect();
        steps.reverse();
        Self(steps)
    }

    /// What can be read after this piece, maybe nothing yet.
    pub fn add(&mut self, piece: Bytes) -> Result<Bytes, Problem> {
        self.0.iter_mut().try_fold(piece, |piece, step| {
            step.add(&piece)
                .map(Bytes::from)
                .map_err(|error| Problem::new("DecodingError", error.to_string()))
        })
    }
}

impl Step {
    fn add(&mut self, piece: &[u8]) -> io::Result<Vec<u8>> {
        let first;
        let mut piece = piece;
        if let Self::Deflate(start) = self {
            start.extend_from_slice(piece);
            if start.len() < 2 {
                return Ok(Vec::new());
            }
            first = std::mem::take(start);
            piece = &first;
            *self = if is_zlib(piece) {
                Self::Zlib(ZlibDecoder::new(Output::default()))
            } else {
                Self::Bare(DeflateDecoder::new(Output::default()))
            };
        }
        let (over, out) = match self {
            Self::Gzip(packed) => (feed(packed, piece)?, std::mem::take(packed.get_mut())),
            Self::Zlib(packed) => (feed(packed, piece)?, std::mem::take(packed.get_mut())),
            Self::Bare(packed) => (feed(packed, piece)?, std::mem::take(packed.get_mut())),
            Self::Brotli(packed) => (feed(packed, piece)?, std::mem::take(packed.get_mut())),
            Self::Deflate(_) | Self::Over => return Ok(Vec::new()),
        };
        if over {
            *self = Self::Over;
        }
        Ok(out.0)
    }
}

/// The two bytes of a zlib header: method 8, and a multiple of 31.
fn is_zlib(start: &[u8]) -> bool {
    start[0] & 0x0f == 8 && u16::from_be_bytes([start[0], start[1]]).is_multiple_of(31)
}

/// True once the packed part is over.
fn feed(into: &mut impl Write, mut piece: &[u8]) -> io::Result<bool> {
    while !piece.is_empty() {
        match into.write(piece)? {
            0 => return Ok(true),
            count => piece = &piece[count..],
        }
    }
    // So that the words of a stream come out as soon as the server has sent them.
    into.flush()?;
    Ok(false)
}

#[cfg(test)]
#[allow(clippy::unwrap_used)]
mod tests {
    use super::*;
    use flate2::Compression;
    use flate2::write::{DeflateEncoder, GzEncoder, ZlibEncoder};

    const TEXT: &[u8] = "data: một\n\ndata: hai\n\n".as_bytes();
    /// `TEXT` by the brotli tool.
    const BROTLI: &[u8] = &[
        0x8b, 0x0b, 0x80, 0x64, 0x61, 0x74, 0x61, 0x3a, 0x20, 0x6d, 0xe1, 0xbb, 0x99, 0x74, 0x0a,
        0x0a, 0x64, 0x61, 0x74, 0x61, 0x3a, 0x20, 0x68, 0x61, 0x69, 0x0a, 0x0a, 0x03,
    ];

    fn packed(encoding: &str) -> Vec<u8> {
        let level = Compression::default();
        match encoding {
            "gzip" => {
                let mut out = GzEncoder::new(Vec::new(), level);
                out.write_all(TEXT).unwrap();
                out.finish().unwrap()
            }
            "zlib" => {
                let mut out = ZlibEncoder::new(Vec::new(), level);
                out.write_all(TEXT).unwrap();
                out.finish().unwrap()
            }
            "bare" => {
                let mut out = DeflateEncoder::new(Vec::new(), level);
                out.write_all(TEXT).unwrap();
                out.finish().unwrap()
            }
            _ => BROTLI.to_vec(),
        }
    }

    fn decoder(name: &'static str) -> Decoder {
        let value = hyper::header::HeaderValue::from_static(name);
        Decoder::of(&HeaderMap::from_iter([(CONTENT_ENCODING, value)]))
    }

    fn read(decoder: &mut Decoder, bytes: &[u8], size: usize) -> Vec<u8> {
        let pieces = bytes.chunks(size);
        let read = pieces.map(|piece| decoder.add(Bytes::copy_from_slice(piece)).unwrap());
        read.collect::<Vec<_>>().concat()
    }

    #[test]
    fn every_encoding_is_undone_however_it_is_cut() {
        for (name, how) in [
            ("GZip", "gzip"),
            ("deflate", "zlib"),
            ("deflate", "bare"),
            ("br", "br"),
        ] {
            for size in [1, 7, 1000] {
                assert_eq!(
                    read(&mut decoder(name), &packed(how), size),
                    TEXT,
                    "{how} by {size}"
                );
            }
            let more = [packed(how), b"behind it".to_vec()].concat();
            assert_eq!(
                read(&mut decoder(name), &more, 1000),
                TEXT,
                "{how} and more"
            );
        }
        assert_eq!(read(&mut decoder("identity"), TEXT, 5), TEXT);
        assert_eq!(read(&mut decoder("zstd"), TEXT, 5), TEXT);
    }

    #[test]
    fn words_come_out_before_the_end() {
        let mut out = GzEncoder::new(Vec::new(), Compression::default());
        out.write_all(TEXT).unwrap();
        out.flush().unwrap();
        assert_eq!(read(&mut decoder("gzip"), out.get_ref(), 1000), TEXT);
    }

    #[test]
    fn a_bomb_and_rubbish_are_errors() {
        let mut out = GzEncoder::new(Vec::new(), Compression::best());
        for _ in 0..70 {
            out.write_all(&vec![0; 1024 * 1024]).unwrap();
        }
        let bomb = out.finish().unwrap();
        for bytes in [bomb, b"not gzip at all".to_vec()] {
            let error = decoder("gzip").add(bytes.into()).unwrap_err();
            assert_eq!(error.kind, "DecodingError");
        }
    }
}
