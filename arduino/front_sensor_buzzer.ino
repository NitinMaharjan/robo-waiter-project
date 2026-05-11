/*
  Front ultrasonic sensor + buzzer for robo waiter.
  Serial format: DIST:42
*/

const int TRIG_PIN = 8;
const int ECHO_PIN = 9;
const int BUZZER_PIN = 11;  // TODO: confirm your buzzer pin
const int STATUS_LED_PIN = LED_BUILTIN;

const unsigned long ULTRASONIC_TIMEOUT_US = 25000;
const unsigned long SAMPLE_INTERVAL_MS = 120;
const long BUZZER_OBSTACLE_THRESHOLD_CM = 20;
const long BUZZER_CLEAR_THRESHOLD_CM = 28;
const unsigned long BUZZER_BEEP_ON_MS = 120;
const unsigned long BUZZER_BEEP_OFF_MS = 180;
const int BUZZER_FREQUENCY = 2000;

bool buzzerLatched = false;
bool buzzerOn = false;
unsigned long lastBuzzerToggleMs = 0;

long measureDistanceCm() {
  digitalWrite(TRIG_PIN, LOW);
  delayMicroseconds(2);
  digitalWrite(TRIG_PIN, HIGH);
  delayMicroseconds(10);
  digitalWrite(TRIG_PIN, LOW);
  unsigned long duration = pulseIn(ECHO_PIN, HIGH, ULTRASONIC_TIMEOUT_US);
  if (duration == 0) return -1;
  return duration / 58;
}

long readStableDistance() {
  long total = 0;
  int count = 0;
  for (int i = 0; i < 3; i++) {
    long reading = measureDistanceCm();
    if (reading > 0) {
      total += reading;
      count++;
    }
    delay(25);
  }
  if (count == 0) return -1;
  return total / count;
}

void updateBuzzer(long distanceCm) {
  if (distanceCm > 0 && distanceCm < BUZZER_OBSTACLE_THRESHOLD_CM) {
    buzzerLatched = true;
  } else if (distanceCm >= BUZZER_CLEAR_THRESHOLD_CM) {
    buzzerLatched = false;
  }

  if (!buzzerLatched) {
    buzzerOn = false;
    noTone(BUZZER_PIN);
    digitalWrite(STATUS_LED_PIN, HIGH);
    return;
  }

  unsigned long now = millis();
  unsigned long interval = buzzerOn ? BUZZER_BEEP_ON_MS : BUZZER_BEEP_OFF_MS;
  if (now - lastBuzzerToggleMs >= interval) {
    buzzerOn = !buzzerOn;
    lastBuzzerToggleMs = now;
    if (buzzerOn) tone(BUZZER_PIN, BUZZER_FREQUENCY);
    else noTone(BUZZER_PIN);
  }
  digitalWrite(STATUS_LED_PIN, LOW);
}

void setup() {
  pinMode(TRIG_PIN, OUTPUT);
  pinMode(ECHO_PIN, INPUT);
  pinMode(BUZZER_PIN, OUTPUT);
  pinMode(STATUS_LED_PIN, OUTPUT);
  digitalWrite(STATUS_LED_PIN, HIGH);
  noTone(BUZZER_PIN);
  Serial.begin(115200);
}

void loop() {
  long distanceCm = readStableDistance();
  updateBuzzer(distanceCm);
  Serial.print("DIST:");
  Serial.println(distanceCm);
  delay(SAMPLE_INTERVAL_MS);
}
