//go:build !capture

package main

import "jdjsModbus/internal/ui"

func debugStart(*ui.Workspace) {}

const appID = "com.jdjs.jdjsmodbus.desktop"
