Feature: Validate a DoomDeck setup

  Scenario: A fresh install passes validation
    Given the user has installed DoomDeck on a Steam Deck
    When the user runs DoomDeck validate
    Then validation passes

  Scenario: Validation without a managed folder fails and does not create one
    Given a Steam user has DOOM + DOOM II installed
    And the user has no managed folder
    When the user runs DoomDeck validate
    Then validation fails
    And the validation report has the failure "No IWADs found"
    And there is still no managed folder

  Scenario: Validation fails when the managed folder has no IWAD
    Given the user has installed DoomDeck on a Steam Deck
    And the user's IWADs are removed from the managed folder
    When the user runs DoomDeck validate
    Then validation fails
    And the validation report has the failure "No IWADs found"

  Scenario: Validation fails when Steam's shortcut file is damaged
    Given the user has installed DoomDeck on a Steam Deck
    And Steam's shortcut file is damaged
    When the user runs DoomDeck validate
    Then validation fails
    And the validation report has the failure "Could not parse shortcuts.vdf"

  Scenario: Validation fails when Steam has two Doom Runner shortcuts
    Given the user has installed DoomDeck on a Steam Deck
    And Steam has a second Doom Runner shortcut
    When the user runs DoomDeck validate
    Then validation fails
    And the validation report has the failure "Multiple Doom Runner Steam shortcuts exist"

  Scenario: Validation warns when the Doom Runner shortcut launches another program
    Given the user has installed DoomDeck on a Steam Deck
    And the Doom Runner shortcut launches a Doom Runner outside the managed folder
    When the user runs DoomDeck validate
    Then validation passes
    And the validation report has the warning "Steam shortcut named Doom Runner exists but exe differs"
