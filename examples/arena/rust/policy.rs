//! A single-change diagnostic on a fixed grid. No access to a trial or ticket.
use std::io::{self, Read};

const GRID: [&str; 6] = ["reference", "mount", "zero", "calibrate", "mid", "high"];

// Distances in the gap between the two thresholds are inconclusive.
fn changed(distance: f64, quiet: f64, clear: f64) -> Option<bool> {
    if distance <= quiet {
        Some(false)
    } else if distance >= clear {
        Some(true)
    } else {
        None
    }
}

fn diagnose([spring, base, zero, standard, mid, high]: [f64; 6]) -> Option<String> {
    let gain = (standard - zero) / 10.0;
    if !(0.8..=1.2).contains(&gain) || spring < 1.0 || base < 0.0 {
        return None;
    }
    // The gauges should add up to the optical excursion. A linear spring
    // should also cover half this distance at half load.
    let total = spring + base;
    let travel = |reading: f64| (reading - zero) / gain;
    if (total - travel(high)).abs() > 0.25 || (total - 2.0 * travel(mid)).abs() > 0.25 {
        return None;
    }
    let optical = zero.abs().max((standard - zero - 10.0).abs());
    let cause = match (
        changed((spring - 10.0).abs(), 0.15, 0.40)?,
        changed(optical, 0.14, 0.24)?,
        changed((base - 0.8).abs(), 0.10, 0.25)?,
    ) {
        (false, false, false) => "nominal",
        (true, false, false) => "specimen",
        (false, true, false) => "sensor",
        (false, false, true) => "mount",
        _ => return None,
    };
    // 0.8 N divided by travel in metres. Invert the 3-sigma endpoints too.
    let k = |mm: f64| 800.0 / mm;
    let margin = 3.0 * 0.035;
    Some(format!(
        "{cause} 0.7 {} {} {}",
        k(spring),
        k(spring + margin),
        k(spring - margin)
    ))
}

fn decide(line: &str) -> Option<String> {
    let mut readings = [None; 6];
    let mut offered = [false; 6];
    for token in line.split_ascii_whitespace() {
        let (name, value) = token.split_once('=').map_or((token, None), |(k, v)| (k, Some(v)));
        let i = GRID.iter().position(|&id| id == name)?;
        if let Some(text) = value {
            let mm = text.parse::<f64>().ok()?;
            if !(-4.0..=25.0).contains(&mm) || readings[i].replace(mm).is_some() {
                return None;
            }
        } else {
            offered[i] = true;
        }
    }
    // A missing gauge makes the optical-only ambiguity impossible to break.
    let mut missing = (0..GRID.len()).filter(|&i| readings[i].is_none());
    if missing.clone().any(|i| !offered[i]) {
        return None;
    }
    if let Some(i) = missing.next() {
        return Some(GRID[i].to_owned());
    }
    diagnose(readings.map(Option::unwrap))
}

fn main() -> io::Result<()> {
    let mut input = String::new();
    io::stdin().take(513).read_to_string(&mut input)?;
    let line = input.strip_suffix('\n').filter(|s| input.len() <= 512 && !s.contains('\n'));
    println!("{}", line.and_then(decide).as_deref().unwrap_or("unresolved"));
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn requests_only_missing_offers() {
        let start = "zero calibrate reference mount high mid";
        assert_eq!(decide(start).as_deref(), Some("reference"));
        assert_eq!(decide(&format!("reference=10 {start}")).as_deref(), Some("mount"));
        assert_eq!(decide("zero calibrate mid high"), None);
        assert_eq!(decide(&format!("mid=NaN {start}")), None);
    }

    #[test]
    fn distinguishes_single_changes() {
        for (cause, values) in [
            ("nominal", [10.0, 0.8, 0.0, 10.0, 5.4, 10.8]),
            ("mount", [10.0, 2.0, 0.0, 10.0, 6.0, 12.0]),
            ("specimen", [11.2, 0.8, 0.0, 10.0, 6.0, 12.0]),
            ("sensor", [10.0, 0.8, 0.2, 11.2, 6.14, 12.08]),
        ] {
            assert_eq!(diagnose(values).unwrap().split_whitespace().next(), Some(cause));
        }
    }

    #[test]
    fn declines_curvature_disagreement_and_ambiguous_changes() {
        assert_eq!(diagnose([11.2, 0.8, 0.0, 10.0, 5.7, 12.0]), None);
        assert_eq!(diagnose([10.0, 0.8, 0.0, 10.0, 5.4, 11.8]), None);
        assert_eq!(diagnose([10.2, 0.8, 0.0, 10.0, 5.5, 11.0]), None);
        assert_eq!(diagnose([11.0, 2.0, 0.0, 10.0, 6.5, 13.0]), None);
    }
}
