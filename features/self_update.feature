Feature: Update DoomDeck itself

  Scenario: Checking for an update names the update archive without downloading it
    Given DoomDeck was installed from a source archive
    And the DoomDeck master branch is at a known commit
    When the user runs DoomDeck self-update --check
    Then DoomDeck shows the installed source and the update archive for that commit
    And DoomDeck downloads nothing
    And the installed DoomDeck source is unchanged

  Scenario: A self-update dry run lists the update steps without downloading
    Given DoomDeck was installed from a source archive
    And the DoomDeck master branch is at a known commit
    When the user runs DoomDeck self-update --dry-run
    Then DoomDeck lists the self-update steps for the update archive for that commit
    And DoomDeck downloads nothing
    And the installed DoomDeck source is unchanged

  Scenario: Self-update refuses to replace a Git checkout
    Given DoomDeck runs from a Git checkout
    And the DoomDeck master branch is at a known commit
    When the user runs DoomDeck self-update
    Then DoomDeck refuses and tells the user to use git pull
    And DoomDeck downloads nothing
    And the installed DoomDeck source is unchanged
