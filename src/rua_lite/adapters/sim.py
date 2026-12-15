"""Robot adapter backed by the built-in planar simulator."""

from __future__ import annotations

from ..sim.world import SimWorld
from ..types import ActionResult, Image, Observation, RobotSpec
from .base import BaseAdapter

SIM_CAPABILITIES = ("observe", "move_to", "rotate", "gripper", "wait", "home", "stop")


class SimAdapter(BaseAdapter):
    """Expose :class:`SimWorld` as a standard robot adapter."""

    def __init__(
        self,
        scene: dict,
        *,
        render: bool = True,
    ):
        self.world = SimWorld(scene)
        self.render = bool(render)
        notes = "Built-in deterministic planar simulator (holonomic motion, no collisions)."
        if self.world.description:
            notes += " " + self.world.description
        self._spec = RobotSpec(
            name=self.world.robot_name,
            kind="simulated",
            capabilities=SIM_CAPABILITIES,
            limits={
                "max_step_m": self.world.limits["max_step_m"],
                "max_rotate_deg": self.world.limits["max_rotate_deg"],
                "max_wait_ms": self.world.limits["max_wait_ms"],
            },
            workspace={axis: list(bounds) for axis, bounds in self.world.workspace.items()},
            home=self.world.home,
            confirm_actions=(),
            notes=notes,
        )

    def describe(self) -> RobotSpec:
        return self._spec

    def observe(self) -> Observation:
        observation = self.world.observe()
        if self.render:
            data = self.world.render_png()
            observation.images = [Image(data, "image/png", "sim camera")]
        return observation

    def act(self, verb: str, args: dict) -> ActionResult:
        return self.world.act(verb, args)

    def close(self) -> None:
        return None


__all__ = ["SIM_CAPABILITIES", "SimAdapter"]
