---
title: "Weather Station - Update"
date: 2026-12-22T12:35:00+01:00
description: "Update on Oasi, my custom-built weather station: monitoring and alerts, forecasting tweaks, redesigned 3D-printed mounts, solar power, and ESP32-S3 firmware fixes."
image: /images/posts/2026-12-22-weather-station-completed/station-deployment.jpg
tags:
  - Weather Station
  - 3D Printing
  - IoT
  - Grafana
  - VictoriaMetrics
  - Golang
  - Python
  - Time-series forecasting
---

Finally the weather station is assembled and deployed, nearly two months after my [first blog post](/posts/2026-10-26-weather-station/) about the project.
Honestly, I thought I would have finished it faster, but I had to pause the project several times along the way.
I also ended up making quite a few changes during assembly as I ran into issues across the microservice system, the 3D-printed parts, and the MCU firmware.

## Microservice system improvements

On the monitoring side, I moved all control-node diagnostic telemetry out of DuckDB and into VictoriaMetrics instead. That keeps frequent health metrics (like radio signal, resets, and sensor faults) from bloating the weather database, and VictoriaMetrics is a lightweight, Prometheus-compatible store that needs very little memory and disk.
To plot actual weather history alongside health metrics, I also exposed a read-only PostgreSQL wire endpoint from the `database` service so Grafana can query DuckDB directly.

From there I consolidated the station dashboards and configured Grafana email alerts through Mailgun SMTP. The alert rules cover:

- Stale base-station heartbeats and control-node readings
- Sensor faults
- Power-related resets

![Grafana Station Health dashboard showing overall status, data freshness, sensor and AS5600 diagnostics, and CC1101 RF link metrics](/images/posts/2026-12-22-weather-station-completed/grafana-metrics.webp)

![Grafana Weather Metrics dashboard showing temperature, dew point, humidity, pressure, wind, precipitation, particulate matter, and hourly temperature range](/images/posts/2026-12-22-weather-station-completed/grafana-measurements.webp)

I also spent some time improving the weather forecasts. The model kept predicting a small chance of rain even on dry days, so I adjusted how rainfall and rain probability are calculated to get more realistic results. I also updated daily forecasts to look at the day in 3-hour steps using up to 400 days of history, and added more sunlight and weather context to help the predictions. In the future, I plan to share an update on how reliable these forecasts are compared to real observations and specialized weather models like ICON-2I or WeatherNext.

On the frontend, I redesigned the web interface to look more like the weather app on Pixel devices. I also improved the visualizations and used [Chrome's Modern Web Guidance](https://developer.chrome.com/docs/modern-web-guidance), a set of agent skills that steers coding agents toward modern, accessible native browser features and best practices instead of outdated workarounds.

## 3D-printed parts modifications

During assembly I found that the mounts I had designed for the air sensor box and the rain gauge both had problems.
For the air sensor box, I had designed the bracket to be attached only with super glue and no bolts, and I also printed it in the wrong orientation so it snapped right along the layer lines.
For the rain gauge, the mount was too thick and impossible to attach to the mast, because I had to install the rain gauge onto the bracket before fixing it to the mast, leaving no room to reach the screws.

![Redesigned wall mount for the Stevenson screen air sensor box](/images/posts/2026-12-22-weather-station-completed/air-box-new-support.png)

![Redesigned thinner mount for the tipping-bucket rain gauge](/images/posts/2026-12-22-weather-station-completed/rain-gauge-new-support.png)

I also read a bit more online about Stevenson screens and learned that a common best practice is a two-layer roof separated by an air gap, so I added a second roof layer to reduce radiant heating and improve weather resistance.

![Stevenson screen double-layer roof with an air gap](/images/posts/2026-12-22-weather-station-completed/air-box-double-roof.png)

My only remaining question is whether the station will keep working cleanly after heavy rain and whether any water will get into the electronics. I will share an update on that after it sees some bad weather.

## MCU firmware optimizations

Initially my plan was to power the weather station directly from mains using a small transformer to step 220 V down to 5 V.
After some planning I realized it wouldn't be as easy as I thought, because laying the cable would have meant breaking into concrete.
So I shifted to a solar panel with a battery. I used Antigravity to estimate power consumption and run simulations with the weather patterns in my region to pick a suitable setup. Ultimately I bought [this 9 W solar panel with a 15,600 mAh battery](https://www.amazon.it/dp/B0D7S69P45).

After that I started assembling the weather station.

![Electrical box with the ESP32-S3 and wiring during assembly](/images/posts/2026-12-22-weather-station-completed/wip-station.jpg)

While running it inside the house, I discovered that my estimated power consumption was wrong because of a bug in the light-sleep configuration that kept it from engaging. That drove power draw way up and cut battery runtime down to around 90 hours.

After applying the fixes, I used a USB-C power monitor to verify the actual consumption and everything behaved as expected. Based on those measurements and my power model, with no solar input at 0 °C the firmware optimizations should push battery life from ~3.6 days to roughly 21 days in calm conditions and 15 days in windy conditions. These are only estimates rather than real-world data, since I haven't run a battery test for that long. Even so, it should give plenty of headroom for winter fog streaks and nights below freezing.

## Final result

Now I have a fully working custom weather station deployed outside that I can use for home automation and weather forecasting. I will probably also share its data publicly after collecting readings for a while.

If I had to estimate how much I spent to build it, it is probably around 90 euros (I didn't keep track of every expense). It might be easier and cheaper to just buy an off-the-shelf station and modify it, but I'm happy I built this one from scratch because I learned a lot about forecasting, firmware optimization, monitoring, microservices, and 3D design along the way.

![Deployed weather station mounted on a wooden mast with the solar panel, anemometer, rain gauge, Stevenson screen, and electronics enclosure](/images/posts/2026-12-22-weather-station-completed/station-deployment.jpg)

Here is the redesigned web interface showing current readings and the hourly forecast:

![Oasi weather station web interface showing current conditions and hourly forecast](/images/posts/2026-12-22-weather-station-completed/web-interface.jpg)