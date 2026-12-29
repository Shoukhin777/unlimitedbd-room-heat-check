# Room Heat Check

Find out how hot a home gets over a year, and whether a white roof, shades, insulation or night air would help most.

**Created and owned by Shoukhin.** Python 3.10 or later, standard library only.

A top-floor flat in a hot city is too warm. Paint the roof white? Add shades? Insulate? This tool runs every hour of a year and compares the options:

    Top-floor flat, 90 m2, weather: Made-up hot town

                                      Too hot  at night    Peak   Cooling to 26 C
    As it is                           3687 h     599 h  37.0 C         15103 kWh
    White roof                         2419 h     287 h  34.4 C         10225 kWh
    Insulated roof, 50 mm              3905 h     942 h  35.1 C         10478 kWh
    Window shades                      3051 h     453 h  35.8 C         12593 kWh
    Windows open at night              2970 h     199 h  36.7 C         14487 kWh
    All together                       1179 h      35 h  32.3 C          6291 kWh

    Heat added as it is: roof sun 46 %, window sun 31 %, wall sun 14 %, people and devices 9 %
    Too hot means above the adaptive comfort limit for that week's weather, without cooling.

This run uses the tool's invented weather, so you can repeat it. Use a real weather file for your own city.

Look at the insulated roof: it helps a home with air conditioning, but without one the heat stays in at night.

## Usage

1. Get a weather file (EPW) for your city, for example from climate.onebuilding.org. To try the tool first, make an invented one: `python tool.py --make-weather example.epw`
2. Describe the home. Start from [example.json](example.json).
3. Run `python tool.py example.json weather.epw`

`u` is the heat that passes through a surface (W/m2K; lower is better), `absorptance` the share of sun it soaks up (white 0.25, bare concrete 0.7), `g` the share of sun that passes the glass, and `shade` the share left after shading. `facing` is a compass bearing. Each entry under `options` changes one thing.

## Method and accuracy

The hourly method is the 5R1C model of ISO 13790, with sun and sky acting on walls and roof. "Too hot" means above the adaptive comfort limit of ASHRAE 55 (80 % acceptability) for that week.

The example was also run in EnergyPlus 25.2, both with real weather for Dhaka, for four of the cases:

- The mean temperature was 0 to 1.2 C lower than in EnergyPlus, and the peak up to 2.7 C lower.
- The cooling need was 5 to 30 % higher than in EnergyPlus.
- Both gave the same order for too-hot hours: white roof best, then shades, then as it is, then the insulated roof.

So trust the comparison between options more than any single number.

## Limits

A first check, not an energy certificate. The whole home has one air temperature, the floor loses no heat, and humidity is left out, although humid air feels hotter. Cooling is the heat to remove, not the electricity used.

## Tests

    python -m unittest -v

The tests run on Linux and Windows with Python 3.10 and 3.13.

## License

MIT
