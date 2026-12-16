Feature: Install a playable DoomRunner Steam shortcut

  Scenario: First install creates one launchable DoomRunner shortcut
    Given a Steam user has DOOM + DOOM II installed
    And DoomDeck can install DoomRunner, UZDoom, an IWAD, and Brutal Doom
    When the user runs DoomDeck install
    Then Steam has exactly one Doom Runner shortcut
    And Steam has a DoomDeck Steam Input profile for the Doom Runner shortcut
    And DoomRunner has a UZDoom engine configured
    And DoomRunner has a Brutal Doom preset with an existing IWAD and mod file
    And the preset launch paths resolve to existing files

  Scenario: Install with explicit ultrawide graphics options
    Given a Steam user has DOOM + DOOM II installed
    And DoomDeck can install DoomRunner, UZDoom, an IWAD, and Brutal Doom
    And the user selects an ultrawide monitor configuration
    When the user runs DoomDeck install
    Then DoomDeck applies the selected ultrawide graphics settings

  Scenario: Reinstall preserves a user's display settings
    Given a Steam user has DOOM + DOOM II installed
    And DoomDeck can install DoomRunner, UZDoom, an IWAD, and Brutal Doom
    When the user runs DoomDeck install
    And the user changes their UZDoom and Doom Runner graphics settings
    And the user runs DoomDeck install again
    Then the user's graphics settings remain unchanged

  Scenario: Updating Doom Runner keeps the user's Doom Runner settings
    Given a Steam user has DOOM + DOOM II installed
    And DoomDeck can install DoomRunner, UZDoom, an IWAD, and Brutal Doom
    When the user runs DoomDeck install
    And the user changes their UZDoom and Doom Runner graphics settings
    And a new Doom Runner release is available
    And the user runs DoomDeck install again
    Then the new Doom Runner release is installed
    And the user's graphics settings remain unchanged

  Scenario: Install stops before updating Doom Runner while it is open
    Given a Steam user has DOOM + DOOM II installed
    And DoomDeck can install DoomRunner, UZDoom, an IWAD, and Brutal Doom
    When the user runs DoomDeck install
    And a new Doom Runner release is available
    And the user runs DoomDeck install again while Doom Runner is open
    Then DoomDeck stops with the error "Doom Runner appears to be running. Close it before rewriting options.json."
    And the Doom Runner folder is unchanged

  Scenario: Desktop installation leaves display and controller defaults to the user
    Given a Steam user has DOOM + DOOM II installed
    And DoomDeck can install DoomRunner, UZDoom, an IWAD, and Brutal Doom
    And the user selects desktop defaults
    When the user runs DoomDeck install
    Then Steam has exactly one Doom Runner shortcut
    And Steam has no DoomDeck Steam Input profile for the Doom Runner shortcut
    And DoomDeck leaves the display resolution and frame rate unforced

  Scenario: Install owned Strife without Doom
    Given a Steam user has Strife game files outside Steam
    And DoomDeck can install DoomRunner, UZDoom, an IWAD, and Brutal Doom
    When the user runs DoomDeck install
    Then Steam has exactly one Doom Runner shortcut
    And DoomRunner has a Strife preset with dialogue and game controls
    And DoomRunner has no Doom or Doom mod presets

  Scenario: Install Freedoom and owned game expansions from separate directories
    Given a Steam user has Freedoom and expansion game files outside Steam
    And DoomDeck can install DoomRunner, UZDoom, an IWAD, and Brutal Doom
    When the user runs DoomDeck install
    Then Steam has exactly one Doom Runner shortcut
    And DoomRunner has Freedoom and expansion presets
    And DoomRunner has no Doom or Doom mod presets

  Scenario: Re-running install updates the setup without duplicate shortcuts
    Given DoomDeck has already created a Doom Runner shortcut
    And an older DoomDeck preset shortcut also exists
    When the user runs DoomDeck install again
    Then Steam still has exactly one Doom Runner shortcut
    And no DoomDeck preset shortcuts remain
