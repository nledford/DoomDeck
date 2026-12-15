Feature: Deploy the Steam Input profile on a Steam Deck

  Scenario: Installing on a Steam Deck gives Doom Runner the DoomDeck Steam Input profile
    Given the user has installed DoomDeck on a Steam Deck
    Then Steam has a DoomDeck Steam Input profile for the Doom Runner shortcut
    And Steam autosaves the DoomDeck Steam Input profile for Doom Runner
    And the Doom Runner shortcut uses the DoomDeck Steam Input profile by default

  Scenario: A Steam Input profile the user made for Doom Runner is kept
    Given a Steam user has DOOM + DOOM II installed
    And DoomDeck can install DoomRunner, UZDoom, an IWAD, and Brutal Doom
    And the user has their own Steam Input profile for Doom Runner
    When the user runs DoomDeck install
    Then the user's own Steam Input profile for Doom Runner is unchanged

  Scenario: Reinstalling on a Steam Deck replaces an older DoomDeck Steam Input profile and keeps a backup
    Given the user has installed DoomDeck on a Steam Deck
    And Steam has an older DoomDeck Steam Input profile for Doom Runner
    When the user runs DoomDeck install again
    Then Steam has a DoomDeck Steam Input profile for the Doom Runner shortcut
    And the older DoomDeck Steam Input profile is replaced
    And the older DoomDeck Steam Input profile is kept in the managed folder's backups
