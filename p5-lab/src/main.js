import p5 from "p5";

new p5((p) => {
  let particles = [];
  const N = 8000;

  p.setup = () => {
    p.createCanvas(p.windowWidth, p.windowHeight);
    p.background(0);
    for (let i = 0; i < N; i++) {
      particles.push(new Particle(p, p.random(p.width), p.random(p.height)));
    }
  };

  p.draw = () => {
    // "Trails" (não limpa completamente)
    p.noStroke();
    p.fill(0, 12);
    p.rect(0, 0, p.width, p.height);

    for (const pt of particles) {
      pt.step();
      pt.draw();
    }
  };

  p.windowResized = () => {
    p.resizeCanvas(p.windowWidth, p.windowHeight);
    p.background(0);
  };

  class Particle {
    constructor(p, x, y) {
      this.p = p;
      this.pos = p.createVector(x, y);
      this.vel = p.createVector(0, 0);
      this.speed = 1.2;
      this.noiseScale = 0.0015;
    }

    step() {
      // Flow field simples via noise -> ângulo
      const a =
        this.p.noise(
          this.pos.x * this.noiseScale,
          this.pos.y * this.noiseScale,
          this.p.frameCount * 0.003
        ) *
        Math.PI *
        6;

      const dir = this.p.createVector(Math.cos(a), Math.sin(a));
      dir.mult(this.speed);

      // Integração (Euler)
      this.vel.lerp(dir, 0.25);
      this.pos.add(this.vel);

      // wrap
      if (this.pos.x < 0) this.pos.x += this.p.width;
      if (this.pos.x > this.p.width) this.pos.x -= this.p.width;
      if (this.pos.y < 0) this.pos.y += this.p.height;
      if (this.pos.y > this.p.height) this.pos.y -= this.p.height;
    }

    draw() {
      this.p.stroke(255, 60);
      this.p.strokeWeight(1);
      this.p.point(this.pos.x, this.pos.y);
    }
  }
});
