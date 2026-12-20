# Weather licence and lawful substitute

Checked 20 Dec 2026 against official provider terms and pricing pages.
This record covers the kickoff weather lane only: temperature, rain,
wind, humidity and elevation at the stadium city or coordinates.

## Finding

The Open-Meteo free API must not fetch for this product. Its terms say
the free API is for non commercial purposes only, and they name
websites or apps with subscriptions and commercial products as
commercial use. The data itself is CC BY 4.0, but that does not make
the free service commercial. A paid Open-Meteo plan grants the
commercial licence. Recent checks of the official pricing page put API
Standard at 29 per month for 1 million calls a month and API
Professional at 99 per month for 5 million calls. The currency shown
at checkout must be confirmed before any purchase, because secondary
records conflict between euro and dollar for the same amounts.

## Options checked

| Route | Price | Commercial use | Fit |
| --- | --- | --- | --- |
| MET Norway Locationforecast | 0, no paid tier | Yes, CC BY 4.0 with attribution, paid apps named as allowed | Global point forecast, hourly in the short range, temperature, humidity, wind, precipitation and model elevation. Chosen. |
| GeoNames web services | 0 | Yes, CC BY with credit | City lookup and elevation data where stadium coordinates are missing. Free service allows 10,000 credits a day and 1,000 an hour per registered username. Chosen for geocoding only. |
| WeatherAPI.com Free | 0 for 100,000 calls a month, Starter 7 dollars a month | Yes on the free plan | Workable fallback. Needs an account and key, a link back is asked for on Free, cache limits apply, and a vendor free plan can change. |
| OpenWeather Free and One Call | 0 for 1,000,000 calls a month on basic APIs; One Call 1,000 calls a day free, then 0.0015 dollars a call; Startup 40 dollars a month | Yes under ODbL with attribution and logo | Workable fallback. The free forecast is 3 hour steps, so kickoff rain would be coarser. |
| ECMWF open data | 0 | Yes, CC BY 4.0 with attribution | Lawful, but raw model files need heavy processing. MET Norway already uses ECMWF for the global forecast outside the Nordic region. |
| US National Weather Service API | 0 | Yes, public domain | Rejected. Coverage is the United States only. |
| Open-Meteo paid | Standard 29 a month, Professional 99 a month, currency to confirm at checkout | Yes on paid plans | Simplest code change, but it is a recurring cost for data that is free elsewhere. Kept as the paid fallback in code behind a key. |
| Nominatim and Photon public servers | 0 | Data licence allows commercial use, server policy does not fit this job | Rejected for geocoding. Bulk and regular scheduled geocoding are restricted on the public Nominatim server, and the Photon public server is fair use with no production promise. |

## What is implemented

1. MET Norway is the default provider in acquire and early acquire.
   Stadium coordinates held in the record come first, then the
   on-disk stadium cache, then one cached GeoNames city lookup.
2. Nothing fetches until a human in authority has accepted the MET
   Norway terms, GOAT_MET_NORWAY_TERMS_ACCEPTED is set to 1, and
   GOAT_WEATHER_CONTACT holds a real contact email, contact website
   or public issue tracker. MET Norway states that accepting its
   terms cannot be delegated to an AI.
3. Requests identify the app and contact in the User-Agent, truncate
   coordinates to four decimals, cache each forecast, honour the
   Expires header, and send If-Modified-Since after expiry. Traffic
   stays sequential per unique point, far below 20 requests a second.
4. GeoNames fetches only when GOAT_GEONAMES_USERNAME holds a
   registered username with free web services enabled. The demo
   username is never used. One search per unknown stadium, then the
   result is cached. A result in the wrong country is rejected.
5. Every weather value keeps venue, latitude, longitude, elevation,
   kickoff hour, temperature, hourly precipitation, wind and
   humidity. A 6 hour precipitation total is stored as its own field
   and never labelled as the hourly field readers threshold on.
6. Attribution travels with the value. Enrichment, story, batch and
   report readers print the recorded source instead of a hard-coded
   provider name. Any subscriber surface that shows weather must
   show the MET Norway credit, and the GeoNames credit where the
   city lookup supplied the coordinates, before launch.
7. Blocked or missing weather stays explicit on every fixture with a
   named reason. Weather never changes a pick.

## Blocker and Peter decision

Code is ready. Live fetching is blocked on three human steps:

1. Peter reads and accepts the MET Norway Terms of Service, then the
   terms flag and a real contact identity are set in the runtime.
2. Peter creates a free GeoNames account, confirms the email, enables
   free web services, and the username is set in the runtime. This is
   only needed for fixtures with no stadium coordinates held.
3. One live smoke run proves coverage on a real slate before the
   next board depends on it.

Recommended decision: approve the MET Norway plus GeoNames route at
0 cost. The alternatives are a WeatherAPI.com free key at 0 cost with
vendor terms, or Open-Meteo Standard at 29 a month with the currency
confirmed at checkout.

ETA: same day once the three steps above are done. The smoke run and
the next acquire are the only remaining work.

## Official sources

- MET Norway terms: https://api.met.no/doc/TermsOfService
- MET Norway FAQ: https://api.met.no/doc/FAQ
- MET Norway Locationforecast: https://api.met.no/weatherapi/locationforecast/2.0/documentation
- GeoNames terms and limits: https://www.geonames.org/export
- GeoNames web services: https://www.geonames.org/export/web-services.html
- Open-Meteo terms: https://open-meteo.com/en/terms
- Open-Meteo pricing: https://open-meteo.com/en/pricing
- WeatherAPI.com pricing: https://www.weatherapi.com/pricing
- OpenWeather pricing: https://openweathermap.org/price
