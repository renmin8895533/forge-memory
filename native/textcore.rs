//! UTF-8 input over pipes only. No crate dependencies, files, or networking.
use std::collections::{HashMap, HashSet};
use std::io::{self, Read, Write};

fn tokens(text: &str) -> HashMap<&str, u32> {
    let mut result = HashMap::new();
    let mut it = text.char_indices().peekable();
    while let Some((mut i, c)) = it.next() {
        let mut j = i + c.len_utf8();
        if ('一'..='鿿').contains(&c) {
            let mut single = true;
            while let Some(&(k, d)) = it.peek() {
                if !('一'..='鿿').contains(&d) {
                    break;
                }
                it.next();
                j = k + d.len_utf8();
                single = false;
                *result.entry(&text[i..j]).or_default() += 1;
                i = k;
            }
            if !single {
                continue;
            }
        } else if c.is_ascii_lowercase() || c.is_ascii_digit() {
            while let Some(&(k, d)) = it.peek() {
                if !(d.is_ascii_lowercase() || d.is_ascii_digit()) {
                    break;
                }
                it.next();
                j = k + 1;
            }
        } else {
            continue;
        }
        *result.entry(&text[i..j]).or_default() += 1;
    }
    result
}

fn index(input: &str, out: &mut impl Write) -> io::Result<()> {
    for line in input.split_terminator('\0') {
        let words = tokens(line);
        writeln!(out, "{}", words.values().sum::<u32>())?;
        for (term, count) in words {
            // Only lowercase ASCII alphanumerics and CJK can reach COPY.
            writeln!(out, "{term}\t#\t{count}")?;
        }
        out.write_all(&[0])?;
    }
    Ok(())
}

fn overlap(input: &str, width: usize, out: &mut impl Write) -> io::Result<()> {
    let (a, b) = input.split_once('\0').expect("two compact strings");
    let a: Vec<_> = a.chars().collect();
    let b: Vec<_> = b.chars().collect();
    let grams: HashSet<_> = b.windows(width).collect();
    let mut end = 0;
    let mut count = 0;
    let mut spans: Vec<(usize, usize)> = Vec::new();
    for (i, window) in a.windows(width).enumerate() {
        if !grams.contains(window) {
            continue;
        }
        let next = i + width;
        count += next - end.max(i);
        if let Some(last) = spans.last_mut().filter(|s| i <= s.1) {
            last.1 = next;
        } else if spans.len() < 5 {
            spans.push((i, next));
        }
        end = next;
    }
    writeln!(out, "{count}")?;
    for (i, j) in spans {
        writeln!(out, "{}", a[i..j.min(i + 36)].iter().collect::<String>())?;
    }
    Ok(())
}

fn is_stop(c: char) -> bool {
    "。！？?!…".contains(c)
}

#[derive(Default)]
struct Style {
    chars: usize,
    paragraphs: usize,
    sentences: usize,
    short: usize,
    dialogue: usize,
    questions: usize,
    ellipses: usize,
}

impl Style {
    fn add(&mut self, line: &str) {
        let a: Vec<_> = line.chars().collect();
        let n = a.len();
        self.paragraphs += 1;
        self.chars += n;
        self.questions += a.iter().filter(|&&c| matches!(c, '?' | '？')).count();
        self.ellipses += line.matches("……").count() + line.matches("...").count();
        // Match reading.SPLIT, including closing quote characters and
        // punctuation runs. Lengths count Unicode scalars, not UTF-8 bytes.
        let mut i = 0;
        while i < n {
            if a[i] == '\n' || is_stop(a[i]) {
                i += 1;
                continue;
            }
            let start = i;
            while i < n && a[i] != '\n' && !is_stop(a[i]) {
                i += 1;
            }
            if i < n && is_stop(a[i]) {
                while i < n && is_stop(a[i]) {
                    i += 1;
                }
                while i < n && "”’」』\"".contains(a[i]) {
                    i += 1;
                }
            }
            let s = &a[start..i];
            if s.iter().any(|&c| !" “”。".contains(c)) {
                self.sentences += 1;
                let len = s
                    .iter()
                    .filter(|&&c| !c.is_whitespace() && !('\u{1c}'..='\u{1f}').contains(&c))
                    .count();
                self.short += usize::from(len <= 12);
            }
        }
        i = 0;
        while i < n {
            let c = a[i];
            i += 1;
            if "“「『\"".contains(c) {
                let start = i;
                while i < n && !"”」』\"\n".contains(a[i]) {
                    i += 1;
                }
                self.dialogue += i - start;
            }
        }
    }
}

fn main() -> io::Result<()> {
    let mut args = std::env::args().skip(1);
    let op = args.next().expect("operation");
    let mut input = String::new();
    io::stdin().read_to_string(&mut input)?;
    let mut out = io::BufWriter::new(io::stdout().lock());
    match op.as_str() {
        "index" => index(&input, &mut out)?,
        "overlap" => {
            let width: usize = args.next().expect("width").parse().expect("numeric width");
            assert!(width > 0);
            overlap(&input, width, &mut out)?;
        }
        "style" => {
            let mut s = Style::default();
            for line in input.split_terminator('\0') {
                s.add(line);
            }
            writeln!(
                out,
                "{} {} {} {} {} {} {}",
                s.chars, s.paragraphs, s.sentences, s.short, s.dialogue, s.questions, s.ellipses
            )?;
        }
        _ => std::process::exit(2),
    }
    out.flush()
}
