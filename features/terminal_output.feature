Feature: Readable output in a terminal

  Scenario: Validation in a terminal colors each result
    Given the user has no managed folder
    When the user runs DoomDeck validate in a terminal
    Then each result in the validation report is colored by its level
    And the validation report reads the same as when it is piped

  Scenario: NO_COLOR turns color off in a terminal
    Given the user has no managed folder
    And the user has set NO_COLOR
    When the user runs DoomDeck validate in a terminal
    Then the validation report has no color
    And the validation report reads the same as when it is piped

  Scenario: Piped output has no terminal styling
    Given the user has no managed folder
    When the user runs DoomDeck validate with its output piped to another program
    Then the validation report has no terminal styling
