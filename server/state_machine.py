from enum import Enum, auto
import logging

logger = logging.getLogger(__name__)


class AgentState(Enum):
    IDLE = auto()
    LISTENING = auto()
    THINKING = auto()
    SPEAKING = auto()
    INTERRUPTED = auto()


class StateMachine:
    VALID_TRANSITIONS: dict[AgentState, set[AgentState]] = {
        AgentState.IDLE: {AgentState.LISTENING},
        AgentState.LISTENING: {AgentState.THINKING, AgentState.IDLE},
        AgentState.THINKING: {AgentState.SPEAKING, AgentState.INTERRUPTED},
        AgentState.SPEAKING: {AgentState.IDLE, AgentState.INTERRUPTED},
        AgentState.INTERRUPTED: {AgentState.LISTENING, AgentState.IDLE},
    }

    def __init__(self) -> None:
        self.state = AgentState.IDLE

    def transition(self, new_state: AgentState) -> None:
        if new_state not in self.VALID_TRANSITIONS[self.state]:
            raise ValueError(f"Invalid transition: {self.state} → {new_state}")
        logger.debug("State: %s → %s", self.state.name, new_state.name)
        self.state = new_state

    def try_transition(self, new_state: AgentState) -> bool:
        """Attempt a transition; return False instead of raising if invalid."""
        if new_state not in self.VALID_TRANSITIONS[self.state]:
            return False
        self.transition(new_state)
        return True
