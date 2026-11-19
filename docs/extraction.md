# Extraction rules (verdict channels)

Used for Mark Wiens, Daily Max and Chris Lewis, whose videos don't score dishes. Input is a
batch file `data/<channel>/review/extract_XX.json` (title, date, description, timestamped
transcript per video). Output is one file per video: `data/<channel>/overrides/<video_id>.json`.

```json
{
  "source": "transcript",
  "country": "India",
  "place": "Lucknow",
  "summary": "2-3 plain sentences: what the video covers, in the third person.",
  "restaurants": [
    {
      "name": "Raheem's",
      "area": "Chowk",
      "city": "Lucknow",
      "state": "Uttar Pradesh",
      "address": "street address if the description gives one, else null",
      "maps_link": "exact Google Maps URL from the description for this place, else null",
      "verdict": "Loved it",
      "quote": "short verbatim quote (max ~25 words) from the transcript backing the verdict",
      "t": "04:12",
      "dishes": [
        {"name": "Nihari", "price": "₹220", "verdict": "Highlight", "quote": "…", "t": "05:30", "notes": null}
      ]
    }
  ]
}
```

## Rules

- One entry per eatery, stall, shop, or home kitchen where food was eaten. Name it the way the
  description or the host says it. A nameless street cart gets a descriptive name such as
  "Pani puri cart near Jama Masjid" (never invent a proper name).
- Leave out places only shown, passed by or talked about, and markets where nothing was eaten.
- Dishes: what the host actually ate there. `price` is copied exactly as stated (description,
  or spoken, e.g. "50 rupees"); null if not stated.
- Verdict labels, from the host's own words and reactions:
  - `Highlight`: called one of the best of the trip or ever, insists viewers must go.
  - `Loved it`: clearly enthusiastic ("so good", "incredible", "amazing").
  - `Good`: positive but measured.
  - `Mixed`: some good, some bad; or says it's fine/okay.
  - `Not for me`: disliked it, too much of something, wouldn't order again.
  - null when the host gives no opinion.
- `quote` must be verbatim from the transcript (or the description) and actually support the
  verdict. `t` is the transcript timestamp (mm:ss or h:mm:ss) where the quote starts.
- No transcript: use the description and title only; verdicts only if the description states
  an opinion.
- Not a food video, or no eatery in the channel's site country: `"restaurants": []`, with
  `country` set to where it was actually filmed.
- Never invent names, prices, or quotes.
