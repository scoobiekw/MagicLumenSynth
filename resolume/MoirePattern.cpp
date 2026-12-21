// "Moire Pattern": one Magic Moire Studio pattern layer as a Resolume (FFGL 2) effect. It
// draws over the clip's picture, blended as the app blends layer B over layer A, so two
// stacked on one clip (say on a black solid) are the app's two layers.
//
// The drawing is all in MoirePattern.frag (embedded at build time as kMoirePatternFrag);
// this file declares the parameters and turns Spin into a rotation (and the spiral curl
// into a bend: MoireCurl.h) each frame.
#include <FFGLSDK.h>
#include <algorithm>
#include <cmath>
#include "MoireCurl.h"
#include "MoirePatternFrag.h"

using namespace ffglqs;

namespace
{
// Same order as PATTERNS in moire_studio.py: the shader switches on this index.
const std::vector< ParamOption::Option > kPatterns = {
	{ "Parallel lines", 0 }, { "Wavy lines", 1 }, { "Concentric circles", 2 }, { "Zone plate", 3 },
	{ "Radial lines", 4 }, { "Spiral", 5 }, { "Log spiral", 6 }, { "Polar grid", 7 },
	{ "Square grid", 8 }, { "Triangle grid", 9 }, { "Checkerboard", 10 }, { "Dot grid (square)", 11 },
	{ "Dot grid (hex)", 12 }, { "Concentric squares", 13 }, { "Concentric diamonds", 14 },
	{ "Concentric hexagons", 15 }, { "Hyperbolic (x*y)", 16 },
};
const int kRadial = 4;
}

// Same order as blend.MODES: the shader's blendLayers() switches on this index.
const std::vector< ParamOption::Option > kBlends = {
	{ "Alpha (over)", 0 }, { "Add", 1 }, { "Difference", 2 }, { "Difference inverted", 3 },
	{ "Mask: XOR", 4 }, { "Mask: intersect", 5 },
};

class MoirePattern : public Effect
{
public:
	MoirePattern()
	{
		SetFragmentShader( kMoirePatternFrag );
		pattern = ParamOption::Create( "Pattern", kPatterns, kRadial );
		Add( pattern );
		spacing = ParamRange::Create( "Spacing", 84.0f, { 6.0f, 600.0f } );
		Add( spacing, "Spacing (px)" );
		Add( ParamRange::Create( "Weight", 0.5f, { 0.05f, 0.95f } ), "Line weight" );
		count = ParamRange::CreateInteger( "Count", 36, { 1, 180 } );
		Add( count, "Count (rays/arms)" );
		spin = ParamRange::Create( "Spin", 4.0f, { -90.0f, 90.0f } );
		Add( spin, "Spin (deg/s)" );
		angle = ParamRange::Create( "Angle", 0.0f, { -180.0f, 180.0f } );
		Add( angle, "Start angle" );
		Add( ParamRange::Create( "OffsetX", 0.0f, { -1.0f, 1.0f } ), "Offset X" );
		Add( ParamRange::Create( "OffsetY", 0.0f, { -1.0f, 1.0f } ), "Offset Y" );
		// Colour as three params the quickstart sends as one vec3 "Color" (white by default)
		Add( Param::Create( "Color", FF_TYPE_RED, 1.0f ), "Color red" );
		Add( Param::Create( "Color_green", FF_TYPE_GREEN, 1.0f ), "Color green" );
		Add( Param::Create( "Color_blue", FF_TYPE_BLUE, 1.0f ), "Color blue" );
		Add( ParamOption::Create( "Blend", kBlends, 0 ), "Blend (over the clip)" );
		Add( ParamRange::Create( "Zoom", 1.0f, { 0.1f, 10.0f } ), "Zoom" );
		curl = ParamOption::Create( "Curl", kCurls, 0 );
		Add( curl, "Spiral curl" );
		// Added in 1.5 (the app's colour alpha), last so saved compositions keep their params
		Add( ParamRange::Create( "Opacity", 1.0f, { 0.0f, 1.0f } ), "Opacity" );
	}

	void Update() override
	{
		// the first frame's deltaTime is the time since the clip was loaded, and a clip left undrawn
		// a while comes back with a long one: cap it for the spin as well as the curl, as Moire Synth
		// does, so the spiral never jumps round and the curl and the spin it eases stay in step
		double dt = std::min( std::max( (double)deltaTime, 0.0 ), 0.1 );
		double ref = (double)std::max( currentViewport.width, currentViewport.height );
		double reach = Curl::Reach( curl->GetValue(), pattern->GetValue(), spacing->GetValue(), count->GetValue(), ref );
		shader.Set( "Bend", (float)( bend.Step( curl->GetValue(), spin->GetValue(), dt ) * reach ) );
		// Accumulate spin so changing its speed doesn't make the pattern jump (and a following
		// spiral's reversal eases: Curl::Speed).
		double speed = bend.Speed( curl->GetValue(), pattern->GetValue(), spin->GetValue() );
		spun = std::fmod( spun + speed * dt, 360.0 );
		double degrees = angle->GetValue() + spun;
		shader.Set( "Rotation", (float)( degrees * 3.14159265358979 / 180.0 ) );
	}

private:
	template< typename P >
	void Add( std::shared_ptr< P > param, const char* displayName = nullptr )
	{
		unsigned int index = (unsigned int)params.size();
		AddParam( param );
		if( displayName )
			SetParamDisplayName( index, displayName, false );
	}

	std::shared_ptr< ParamRange > spacing, count, spin, angle;
	std::shared_ptr< ParamOption > pattern, curl;
	Curl bend;
	double spun = 0.0;
};

// A new ID: it was a source ("MMSP") up to 1.5.0-rc.1, and Resolume can't load a saved
// source as an effect.
static PluginInstance plugin = Effect::CreatePlugin< MoirePattern >( {
	"MMPE",         // unique 4-character plugin ID
	"Moire Pattern" // name shown in Resolume's Effects list (max 16 characters)
} );
