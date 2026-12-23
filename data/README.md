# Local history extract

`scada_extract.csv` holds 10-minute SCADA for turbines **T01** (2016-04-18 to 2016-07-18) and **T06** (2017-07-18 to 2017-10-17). Those windows match the serving timeline in [wind-digital-twin](https://github.com/mehmetertac/wind-digital-twin). The rows come from that repo's **synthetic** EDP files, not a live historian. The extract includes `Amb_WindSpeed_Avg` because `/twin/score` needs that column.

`python scripts/build_history_db.py` loads this extract plus a synthetic alarm log into `storage/history.sqlite`. Tools open that file read-only.

The 2026 alarm timestamps in `eval/alarms.yaml` sit outside this extract. Twin tools then return `unavailable` rather than inventing a window. `/twin/score` also returns no points when the window has too few operating samples (power above 50 kW). T06 in October 2017 is often in that state before the logged gearbox failure, so those tasks expect `unavailable`.
