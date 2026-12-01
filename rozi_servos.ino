#include <Servo.h>

const int LEFT_HAND_PIN = 10;
const int RIGHT_HAND_PIN = 9;
const int LEFT_DIR = -1;   // برعکس برای دست چپ
const int RIGHT_DIR = 1;
const int DOWN_ANGLE = 28;
const int BREATHE_AMOUNT = 8;
const int UP_ANGLE = 125;
const int TALK_AMOUNT = 20;
const float BREATH_HZ = 0.25f;

Servo leftHand;
Servo rightHand;
bool talking = false;
float posL = DOWN_ANGLE;
float posR = DOWN_ANGLE;

int clamp_angle(float value) {
  if (value < 0) return 0;
  if (value > 180) return 180;
  return (int)(value + 0.5f);
}

void setup() {
  Serial.begin(9600);
  leftHand.attach(LEFT_HAND_PIN);
  rightHand.attach(RIGHT_HAND_PIN);
  leftHand.write(DOWN_ANGLE);
  rightHand.write(DOWN_ANGLE);
}

void loop() {
  while (Serial.available()) {
    char c = Serial.read();
    if (c == 'T') talking = true;
    if (c == 'B') talking = false;
  }

  float t = millis() / 1000.0f;
  float targetL;
  float targetR;
  if (!talking) {
    float breath = sin(t * 2.0f * PI * BREATH_HZ) * BREATHE_AMOUNT;
    targetL = DOWN_ANGLE + breath * LEFT_DIR;
    targetR = DOWN_ANGLE + breath * RIGHT_DIR;
  } else {
    float g1 = sin(t * 7.2f) * TALK_AMOUNT;
    float g2 = sin(t * 5.1f + 1.2f) * TALK_AMOUNT;
    targetL = UP_ANGLE + g1 * LEFT_DIR;
    targetR = UP_ANGLE + g2 * RIGHT_DIR;
  }

  posL += (targetL - posL) * 0.08f;
  posR += (targetR - posR) * 0.08f;
  leftHand.write(clamp_angle(posL));
  rightHand.write(clamp_angle(posR));
  delay(15);
}
