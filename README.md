# BattWatch

Лёгкий монитор и трекер здоровья аккумулятора для Ubuntu/GNOME в системном трее (Python + GTK 3 + Cairo + systemd user timer).

- **Статистика:** заряд, ETA, мощность, здоровье АКБ, графики за 24 часа и 7 дней, оценка экранного времени.
- **Здоровье АКБ:** износ, реальная и заводская ёмкость, напряжение, циклы (или эквивалентные циклы, если контроллер не отдаёт счётчик), динамика деградации.

## Установка

Скачайте `battwatch_1.0.0_all.deb` из раздела **Releases** и установите двойным кликом или командой:

```bash
sudo apt install ./battwatch_1.0.0_all.deb
```

После установки перезайдите в сеанс (или запустите BattWatch из меню приложений и включите таймер):

```bash
systemctl --user daemon-reload
systemctl --user enable --now battwatch-collector.timer
```

Если значок не появился в панели Ubuntu, включите расширение трея:

```bash
gnome-extensions enable ubuntu-appindicators@ubuntu.com
```

## Сборка .deb из исходников

```bash
./build_deb.sh
```

Пакет появится в `dist/`.

## Удаление

```bash
sudo apt remove battwatch
```

История замеров хранится отдельно в `~/.local/share/battwatch/history.db`.
