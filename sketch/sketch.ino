/*
 * AI Plant Monitor - MCU side (Arduino UNO Q, STM32U585 on Zephyr)
 *
 * Reads the Modulino I2C nodes (Thermo, Light, Latch Relay) and the analog
 * capacitive soil moisture sensor, then streams the values to the Linux/MPU
 * side over the Bridge. Relay switching is commanded from Python.
 *
 * Wiring:
 *   - Modulino Thermo / Light / Latch Relay: Qwiic chain (I2C)
 *   - Capacitive soil moisture v1.2: VCC -> 5V, GND -> GND, AOUT -> A0
 *     (power from 5V so the on-board NE555 has enough headroom; the 0-3.0V
 *      output is safe for the 3.3V ADC)
 */

#include <Arduino_RouterBridge.h>
#include <Modulino.h>

ModulinoThermo     thermo;
ModulinoLight      light;
ModulinoLatchRelay relay;

const int SOIL_PIN = A0;

// Latest cached readings (updated in loop, never touched from RPC callbacks)
float g_temp  = 0.0f;
float g_hum   = 0.0f;
int   g_lux   = 0;
int   g_ir    = 0;
int   g_soil  = 0;
int   g_relay = 0;

// Pending relay command from Python: -1 = none, 0 = reset/off, 1 = set/on
volatile int g_relayCmd = -1;

unsigned long g_lastRead = 0;
const unsigned long READ_INTERVAL_MS = 1000;

// Called by Python via Bridge.notify("set_relay", 0|1).
// Only records the request; the I2C write happens in loop() to keep all
// Modulino/I2C access on a single thread.
void onSetRelay(int state) {
  g_relayCmd = state ? 1 : 0;
}

void setup() {
  Serial.begin(115200);

  Modulino.begin();
  thermo.begin();
  light.begin();
  relay.begin();

  Bridge.begin();
  Bridge.provide("set_relay", onSetRelay);

  g_relay = (relay.getStatus() > 0) ? 1 : 0;
}

void loop() {
  // Apply a pending relay command (I2C write kept out of the RPC callback)
  if (g_relayCmd != -1) {
    if (g_relayCmd == 1) {
      relay.set();
    } else {
      relay.reset();
    }
    g_relayCmd = -1;
  }

  unsigned long now = millis();
  if (now - g_lastRead >= READ_INTERVAL_MS) {
    g_lastRead = now;

    g_temp = thermo.getTemperature();
    g_hum  = thermo.getHumidity();

    if (light.update()) {
      g_lux = light.getLux();
      g_ir  = light.getIR();
    }

    g_soil  = analogRead(SOIL_PIN);
    g_relay = (relay.getStatus() > 0) ? 1 : 0;

    // CSV: temperature,humidity,lux,ir,soilRaw,relayState
    String payload = String(g_temp, 2) + "," +
                     String(g_hum, 2)  + "," +
                     String(g_lux)     + "," +
                     String(g_ir)      + "," +
                     String(g_soil)    + "," +
                     String(g_relay);

    Bridge.notify("sensors", payload);
  }

  delay(20);
}
